from flask import Flask, render_template, request, redirect, url_for, abort
from db import get_db
from import_cards import generate_cards, MAX_CHARS

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/decks")
def decks():
    db = get_db()
    all_decks = db.execute(
        "SELECT id, title FROM decks ORDER BY id DESC"
    ).fetchall()
    db.close()
    return render_template("decks.html", decks=all_decks)


@app.route("/decks/new", methods=["GET", "POST"])
def new_deck():
    if request.method == "POST":
        title = request.form["title"].strip()
        if not title:
            return render_template("new_deck.html", error="Please enter a title.")
        db = get_db()
        cur = db.execute("INSERT INTO decks (title) VALUES (?)", (title,))
        db.commit()
        deck_id = cur.lastrowid
        db.close()
        return redirect(url_for("show_deck", deck_id=deck_id))
    return render_template("new_deck.html", error=None)


@app.route("/decks/<int:deck_id>")
def show_deck(deck_id):
    db = get_db()
    deck = db.execute(
        "SELECT id, title FROM decks WHERE id = ?", (deck_id,)
    ).fetchone()
    if deck is None:
        db.close()
        abort(404)
    cards = db.execute(
        "SELECT id, front, back FROM cards WHERE deck_id = ? ORDER BY id",
        (deck_id,),
    ).fetchall()
    db.close()
    return render_template("deck.html", deck=deck, cards=cards)


@app.route("/decks/<int:deck_id>/add", methods=["GET", "POST"])
def add_card(deck_id):
    db = get_db()
    deck = db.execute(
        "SELECT id, title FROM decks WHERE id = ?", (deck_id,)
    ).fetchone()
    if deck is None:
        db.close()
        abort(404)

    if request.method == "POST":
        front = request.form["front"].strip()
        back = request.form["back"].strip()
        if not front or not back:
            db.close()
            return render_template(
                "add_card.html", deck=deck, error="Both sides are required."
            )
        db.execute(
            "INSERT INTO cards (deck_id, front, back) VALUES (?, ?, ?)",
            (deck_id, front, back),
        )
        db.commit()
        db.close()
        return redirect(url_for("show_deck", deck_id=deck_id))

    db.close()
    return render_template("add_card.html", deck=deck, error=None)

@app.route("/decks/<int:deck_id>/import", methods=["GET", "POST"])
def import_text(deck_id):
    db = get_db()
    deck = db.execute(
        "SELECT id, title FROM decks WHERE id = ?", (deck_id,)
    ).fetchone()
    if deck is None:
        db.close()
        abort(404)

    error = None
    text = ""
    if request.method == "POST":
        text = request.form["text"].strip()
        if len(text) < 50:
            error = "Please paste at least a few sentences."
        elif len(text) > MAX_CHARS:
            error = f"Text is too long. The maximum is {MAX_CHARS} characters."
        else:
            try:
                new_cards = generate_cards(text)
            except RuntimeError:
                error = "Could not generate cards right now. Please try again."
            else:
                db.executemany(
                    "INSERT INTO cards (deck_id, front, back) VALUES (?, ?, ?)",
                    [(deck_id, c["front"], c["back"]) for c in new_cards],
                )
                db.commit()
                db.close()
                return redirect(url_for("show_deck", deck_id=deck_id))

    db.close()
    return render_template(
        "import_text.html", deck=deck, error=error, text=text, max_chars=MAX_CHARS
    )