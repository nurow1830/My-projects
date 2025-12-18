from flask import Flask, render_template, request, redirect, url_for, session, send_from_directory
import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

app = Flask(__name__)
app.secret_key = "super_secret_key"

UPLOAD_FOLDER = "uploads"
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
DB_PATH = "instance/app.db"
if not os.path.exists("instance"):
    os.makedirs("instance")


# ===== Инициализация базы данных =====
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            password TEXT,
            avatar TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            content TEXT,
            file TEXT,
            type TEXT,
            user_id INTEGER
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS likes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER,
            user_id INTEGER
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER,
            user_id INTEGER,
            text TEXT
        )
    """)

    conn.commit()
    conn.close()


init_db()


def get_db():
    return sqlite3.connect(DB_PATH)


# ===== Декоратор для авторизации =====
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


# ===== Главная страница: лента постов =====
@app.route("/")
@login_required
def index():
    conn = get_db()
    posts_raw = conn.execute("""
        SELECT posts.id, posts.title, posts.content, posts.file, posts.type, posts.user_id, users.username
        FROM posts
        LEFT JOIN users ON posts.user_id = users.id
        ORDER BY posts.id DESC
    """).fetchall()

    # Подготовка лайков
    user_likes_raw = conn.execute("SELECT post_id FROM likes WHERE user_id=?", (session["user_id"],)).fetchall()
    user_likes = {row[0] for row in user_likes_raw}

    # Подготовка комментариев
    comments_raw = conn.execute("""
        SELECT comments.post_id, comments.text, users.username
        FROM comments
        LEFT JOIN users ON comments.user_id = users.id
    """).fetchall()
    comments = {}
    for post_id, text, username in comments_raw:
        comments.setdefault(post_id, []).append({"text": text, "username": username})

    conn.close()
    return render_template("index.html", posts=posts_raw, user_likes=user_likes, comments=comments)


# ===== Регистрация =====
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        password2 = request.form["password2"]

        if password != password2:
            return "Пароли не совпадают!"

        conn = get_db()
        try:
            conn.execute(
                "INSERT INTO users (username, password) VALUES (?, ?)",
                (username, generate_password_hash(password))
            )
            conn.commit()
        except sqlite3.IntegrityError:
            return "Такой пользователь уже существует!"
        finally:
            conn.close()
        return redirect(url_for("login"))

    return render_template("register.html")


# ===== Вход =====
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        conn.close()

        if user and check_password_hash(user[2], password):
            session["user_id"] = user[0]
            session["username"] = user[1]
            return redirect(url_for("index"))
        else:
            return "Неверный логин или пароль!"

    return render_template("login.html")


# ===== Выход =====
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ===== Создание поста =====
@app.route("/add_post", methods=["GET", "POST"])
@login_required
def add_post():
    if request.method == "POST":
        title = request.form.get("title")
        content = request.form.get("content", "")
        file = request.files.get("file")

        filename = None
        post_type = "text"

        if file and file.filename != "":
            filename = file.filename
            file_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            file.save(file_path)

            if filename.lower().endswith((".mp4", ".mov", ".avi")):
                post_type = "video"
            else:
                post_type = "image"

        conn = get_db()
        conn.execute(
            "INSERT INTO posts (title, content, file, type, user_id) VALUES (?, ?, ?, ?, ?)",
            (title, content, filename, post_type, session["user_id"])
        )
        conn.commit()
        conn.close()

        return redirect(url_for("index"))

    return render_template("add.html")


# ===== Лайк поста =====
@app.route("/like/<int:post_id>", methods=["POST"])
@login_required
def like(post_id):
    conn = get_db()
    exists = conn.execute(
        "SELECT id FROM likes WHERE post_id=? AND user_id=?", (post_id, session["user_id"])
    ).fetchone()
    if not exists:
        conn.execute(
            "INSERT INTO likes (post_id, user_id) VALUES (?, ?)", (post_id, session["user_id"])
        )
        conn.commit()
    conn.close()
    return redirect(url_for("index"))


# ===== Комментарий =====
@app.route("/comment/<int:post_id>", methods=["POST"])
@login_required
def comment(post_id):
    text = request.form.get("comment")
    if text:
        conn = get_db()
        conn.execute(
            "INSERT INTO comments (post_id, user_id, text) VALUES (?, ?, ?)",
            (post_id, session["user_id"], text)
        )
        conn.commit()
        conn.close()
    return redirect(url_for("index"))

# ===== Просмотр всех загруженных файлов =====
@app.route("/uploads_list")
@login_required
def uploads_list():
    files = os.listdir(app.config["UPLOAD_FOLDER"])
    return render_template("uploads.html", files=files)


# ===== Отдаём файлы =====
@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


# ===== Удаление поста =====
@app.route("/delete_post/<int:post_id>", methods=["POST"])
@login_required
def delete_post(post_id):
    conn = get_db()
    post = conn.execute("SELECT * FROM posts WHERE id=? AND user_id=?", (post_id, session["user_id"])).fetchone()
    if post:
        conn.execute("DELETE FROM posts WHERE id=?", (post_id,))
        conn.execute("DELETE FROM likes WHERE post_id=?", (post_id,))
        conn.execute("DELETE FROM comments WHERE post_id=?", (post_id,))
        conn.commit()
    conn.close()
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)
