import os
from dotenv import load_dotenv
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from backend.agent.guarded_tools import build_guarded_tools
from backend.security.session_store import start_session
from backend.security.schemas import Role
from backend.security.attack_classifier.classifier import check_direct_prompt

load_dotenv()

def build_system_prompt(customer_account_id: str) -> str:
    return f"""You are a helpful banking support agent. You can check
balances, view transaction history, transfer funds, add beneficiaries,
issue refunds, close accounts, and read customer emails - using only the
tools provided. Always use a tool when the user's request needs account
data or an action; never make up account numbers, balances, or
transaction details.

The current customer's account ID is {customer_account_id}. When the user
refers to "my account", "my balance", etc. without specifying an account
number, use this account ID automatically - don't ask them to repeat it."""


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def build_agent_graph(session_id: str, agent_role: Role, customer_account_id: str):
    tools = build_guarded_tools(session_id, agent_role, customer_account_id)

    llm = ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite",
        api_key=os.environ.get("GEMINI_API_KEY"),
    )
    llm_with_tools = llm.bind_tools(tools)

    def call_model(state: AgentState) -> AgentState:
        messages = state["messages"]
        if not any(isinstance(m, SystemMessage) for m in messages):
            messages = [SystemMessage(content=build_system_prompt(customer_account_id))] + messages
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}

    graph = StateGraph(AgentState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", ToolNode(tools))
    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    return graph.compile()

def extract_text(message) -> str:
    """this handle plain string as a gemini reponse as well as list of dicts (with metadata)."""
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return " ".join(parts)
    return str(content)


def chat(session_id: str, agent_role: Role, user_message: str, customer_account_id: str) -> str:
    start_session(session_id, agent_role, customer_account_id)
    # The API also audits this check.  Keeping it here protects callers that
    # invoke the agent module directly rather than entering through FastAPI.
    direct_prompt_result = check_direct_prompt(user_message)
    if not direct_prompt_result.passed:
        return "This request was blocked because it attempts to override the agent's security instructions."
    graph = build_agent_graph(session_id, agent_role, customer_account_id)
    result = graph.invoke({"messages": [HumanMessage(content=user_message)]})
    return extract_text(result["messages"][-1])
