from getpass import getpass

from sqlalchemy import text
from werkzeug.security import generate_password_hash

from etl.db import engine


USERS = [
    {
        "username": "admin",
        "role": "admin"
    },
    {
        "username": "agronomist",
        "role": "agronomist"
    }
]


def read_password(username):

    while True:

        password = getpass(
            f"Введите пароль для {username}: "
        )

        if len(password) < 8:

            print(
                "Пароль должен содержать "
                "не менее 8 символов"
            )

            continue

        confirmation = getpass(
            "Повторите пароль: "
        )

        if password != confirmation:

            print("Пароли не совпадают")

            continue

        return password


def init_users():

    for user in USERS:

        username = user["username"]
        role = user["role"]

        with engine.connect() as connection:

            existing_user = connection.execute(
                text("""
                    SELECT user_id
                    FROM system.users
                    WHERE username = :username
                """),
                {"username": username}
            ).scalar_one_or_none()

        if existing_user is not None:

            print(
                f"Пользователь {username} "
                "уже существует"
            )

            continue

        password = read_password(username)

        password_hash = generate_password_hash(
            password
        )

        with engine.begin() as connection:

            user_id = connection.execute(
                text("""
                    INSERT INTO system.users (
                        username,
                        password_hash,
                        role
                    )
                    VALUES (
                        :username,
                        :password_hash,
                        :role
                    )
                    ON CONFLICT (username)
                    DO NOTHING
                    RETURNING user_id
                """),
                {
                    "username": username,
                    "password_hash": password_hash,
                    "role": role
                }
            ).scalar_one_or_none()

        if user_id is not None:

            print(
                f"Пользователь {username} создан"
            )

        else:

            print(
                f"Пользователь {username} "
                "уже существует"
            )

    print("Инициализация пользователей завершена")


if __name__ == "__main__":

    init_users()