from datetime import datetime, timedelta, timezone

INTERVALS_DAYS = [1, 3, 7, 14]
RETRY_MINUTES = 10


def _utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse(timestamp):
    return datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")


def get_study_cards(db, user_id, deck_id, limit=10, include_all=False):
    cards = db.execute(
        "SELECT id, front, back FROM cards WHERE deck_id = ? ORDER BY id",
        (deck_id,),
    ).fetchall()

    if include_all:
        return cards

    now = _utc_now()
    new_cards = []
    due_cards = []

    for card in cards:
        history = db.execute(
            "SELECT reviewed_at, correct FROM reviews "
            "WHERE user_id = ? AND card_id = ? ORDER BY reviewed_at, id",
            (user_id, card["id"]),
        ).fetchall()

        if not history:
            new_cards.append(card)
            continue

        streak = 0
        for review in reversed(history):
            if review["correct"] == 1:
                streak += 1
            else:
                break

        last_time = _parse(history[-1]["reviewed_at"])
        if streak == 0:
            due_at = last_time + timedelta(minutes=RETRY_MINUTES)
        else:
            days = INTERVALS_DAYS[min(streak, len(INTERVALS_DAYS)) - 1]
            due_at = last_time + timedelta(days=days)

        if now >= due_at:
            due_cards.append((due_at, card))

    due_cards.sort(key=lambda pair: pair[0])
    ordered = [card for _, card in due_cards] + new_cards
    return ordered[:limit]