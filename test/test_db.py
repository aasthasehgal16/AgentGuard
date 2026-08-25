import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

database_url = os.getenv("DATABASE_URL")

try:
    conn = psycopg.connect(database_url)

    with conn.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user;")
        result = cursor.fetchone()

    print("Database connection successful!")
    print("Database:", result[0])
    print("User:", result[1])

    conn.close()

except Exception as e:
    print("Database connection failed!")
    print(e)