import mysql.connector
from mysql.connector import pooling
import os

_pool = None

def get_pool():
    global _pool
    if _pool is None:
        _pool = pooling.MySQLConnectionPool(
            pool_name="byteminds",
            pool_size=5,
            host=os.getenv("DB_HOST", "localhost"),
            port=int(os.getenv("DB_PORT", 3306)),
            database=os.getenv("DB_NAME", "byteminds"),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD", ""),
            autocommit=True,
        )
    return _pool

def get_db():
    return get_pool().get_connection()

def init_db():
    """Create database and tables if they don't exist."""
    conn = mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        autocommit=True,
    )
    cursor = conn.cursor()
    db_name = os.getenv("DB_NAME", "byteminds")
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS {db_name}")
    cursor.execute(f"USE {db_name}")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id         BIGINT AUTO_INCREMENT PRIMARY KEY,
            email      VARCHAR(255) NOT NULL UNIQUE,
            name       VARCHAR(255),
            gmail_token TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS emails (
            id          BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id     BIGINT NOT NULL,
            gmail_id    VARCHAR(255) UNIQUE,
            sender      VARCHAR(255),
            subject     TEXT,
            body        LONGTEXT,
            received_at TIMESTAMP NULL,
            processed   BOOLEAN DEFAULT FALSE,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id          BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id     BIGINT NOT NULL,
            email_id    BIGINT,
            title       VARCHAR(500) NOT NULL,
            description TEXT,
            priority    ENUM('HIGH','MEDIUM','LOW') DEFAULT 'MEDIUM',
            deadline    DATE,
            sender      VARCHAR(255),
            is_done     BOOLEAN DEFAULT FALSE,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (email_id) REFERENCES emails(id) ON DELETE SET NULL
        )
    """)
    try:
        cursor.execute("CREATE INDEX idx_tasks_user_id  ON tasks(user_id)")
    except Exception:
        pass
    try:
        cursor.execute("CREATE INDEX idx_tasks_priority ON tasks(priority)")
    except Exception:
        pass
    try:
        cursor.execute("CREATE INDEX idx_emails_user_id ON emails(user_id)")
    except Exception:
        pass

    cursor.close()
    conn.close()
    print("✅ Database initialised")
