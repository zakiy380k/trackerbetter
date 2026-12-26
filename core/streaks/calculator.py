from datetime import date, timedelta

def calculate_streak(completed_days: list[date], today: date) -> int:
    days = set(completed_days)

    streak = 0
    current_day = today

    if current_day not in days:
        current_day -= timedelta(days=1)
    while current_day in days:
        streak += 1
        current_day -= timedelta(days=1)
    return streak

def calculate_best_streak(completed_days: list[date]) -> int:
    days = set(completed_days)

    best_streak = 0

    for day in days:
        if day - timedelta(days=1) not in days:
            current_streak = 0
            current_day = day

            while current_day in days:
                current_streak += 1
                current_day += timedelta(days=1)

            best_streak = max(best_streak, current_streak)
    return best_streak