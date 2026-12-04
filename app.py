import os

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from db import get_db, init_db
from import_cards import MAX_CHARS, QuotaError, generate_cards
from scheduler import get_study_cards

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
init_db()


def get_user_id():
    """Return this visitor's user id, creating an anonymous user if needed."""
    db = get_db()
    user_id = session.get("user_id")
    if user_id is not None:
        row = db.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            user_id = None
    if user_id is None:
        cur = db.execute("INSERT INTO users DEFAULT VALUES")
        db.commit()
        user_id = cur.lastrowid
        session["user_id"] = user_id
        session.permanent = True
    db.close()
    return user_id


def get_owned_deck(db, deck_id, user_id):
    return db.execute(
        "SELECT id, title FROM decks WHERE id = ? AND user_id = ?",
        (deck_id, user_id),
    ).fetchone()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/decks")
def decks():
    user_id = get_user_id()
    db = get_db()
    all_decks = db.execute(
        "SELECT id, title FROM decks WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    db.close()
    return render_template("decks.html", decks=all_decks)


@app.route("/decks/new", methods=["GET", "POST"])
def new_deck():
    user_id = get_user_id()
    if request.method == "POST":
        title = request.form["title"].strip()
        if not title:
            return render_template("new_deck.html", error="Please enter a title.")
        db = get_db()
        cur = db.execute(
            "INSERT INTO decks (user_id, title) VALUES (?, ?)", (user_id, title)
        )
        db.commit()
        deck_id = cur.lastrowid
        db.close()
        return redirect(url_for("show_deck", deck_id=deck_id))
    return render_template("new_deck.html", error=None)


@app.route("/decks/<int:deck_id>")
def show_deck(deck_id):
    user_id = get_user_id()
    db = get_db()
    deck = get_owned_deck(db, deck_id, user_id)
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
    user_id = get_user_id()
    db = get_db()
    deck = get_owned_deck(db, deck_id, user_id)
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
    user_id = get_user_id()
    db = get_db()
    deck = get_owned_deck(db, deck_id, user_id)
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
            except QuotaError:
                error = (
                    "The free AI limit for today has been reached. "
                    "Please try again tomorrow, or add cards by hand."
                )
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


@app.route("/study/<int:deck_id>")
def study(deck_id):
    user_id = get_user_id()
    db = get_db()
    deck = get_owned_deck(db, deck_id, user_id)
    if deck is None:
        db.close()
        abort(404)
    include_all = request.args.get("all") == "1"
    cards = get_study_cards(db, user_id, deck_id, include_all=include_all)
    db.close()
    return render_template(
        "study.html", deck=deck, cards=[dict(card) for card in cards]
    )


@app.route("/api/review", methods=["POST"])
def api_review():
    user_id = get_user_id()
    data = request.get_json(silent=True) or {}

    card_id = data.get("card_id")
    correct = data.get("correct")
    response_ms = data.get("response_ms", 0)
    if (
        not isinstance(card_id, int)
        or not isinstance(correct, bool)
        or not isinstance(response_ms, (int, float))
    ):
        return jsonify({"error": "bad request"}), 400
    response_ms = int(max(0, min(response_ms, 600000)))

    db = get_db()
    card = db.execute(
        "SELECT cards.id FROM cards JOIN decks ON cards.deck_id = decks.id "
        "WHERE cards.id = ? AND decks.user_id = ?",
        (card_id, user_id),
    ).fetchone()
    if card is None:
        db.close()
        return jsonify({"error": "card not found"}), 404

    db.execute(
        "INSERT INTO reviews (user_id, card_id, correct, response_ms) "
        "VALUES (?, ?, ?, ?)",
        (user_id, card_id, 1 if correct else 0, response_ms),
    )
    db.commit()
    db.close()
    return jsonify({"ok": True})