"""Sport modules. Each one supplies positions, the weekly match day template, sport specific
load measures (soccer: minutes and top speed; volleyball: jumps, sets, and swings), and the
coach data entry screens for those measures. Add a sport by copying one of these files."""
from sports import soccer, volleyball

SPORTS = {"soccer": soccer, "volleyball": volleyball}


def get_sport(name):
    try:
        return SPORTS[str(name).lower()]
    except KeyError:
        raise ValueError(f"Unknown sport '{name}'. Available: {', '.join(SPORTS)}")
