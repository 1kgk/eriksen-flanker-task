import argparse
import csv
import os
import random
import re
import select
import shutil
import sys
import termios
import time
import tty
from datetime import datetime
from pathlib import Path
from statistics import mean

KEYS = {"f": "left", "j": "right"}
SYMBOLS = {"left": "<", "right": ">", "neutral": "-"}
CONDITIONS = ("congruent", "incongruent", "neutral")

FIXATION_MS = 500
RESPONSE_WINDOW_MS = 1500        
ITI_RANGE_MS = (800, 1200)       
FEEDBACK_MS = 600                
PRACTICE_REPS = 2                

DATA_DIR = Path(__file__).resolve().parent / "data"
FIELDS = [
    "participant", "seed", "started", "phase", "block", "trial", "condition",
    "target", "flankers", "response", "correct", "rt_ms",
]


class QuitTask(Exception):
    """Raised when the participant presses Esc to stop the task early."""


def flankers_for(condition, target):
    if condition == "congruent":
        return target
    if condition == "incongruent":
        return "right" if target == "left" else "left"
    return "neutral"


def build_block(rng, reps):
    trials = [(c, t) for c in CONDITIONS for t in ("left", "right")] * reps
    rng.shuffle(trials)
    return trials


def show(text=""):
    columns, rows = shutil.get_terminal_size()
    lines = text.split("\n")
    top = max(1, (rows - len(lines)) // 2 + 1)
    output = "\x1b[2J"
    for i, line in enumerate(lines):
        left = max(1, (columns - len(line)) // 2 + 1)
        output += f"\x1b[{top + i};{left}H{line}"
    sys.stdout.write(output)
    sys.stdout.flush()


def read_keys(timeout):
    fd = sys.stdin.fileno()
    if not select.select([fd], [], [], max(0, timeout))[0]:
        return ""
    data = os.read(fd, 64)
    if not data or data == b"\x1b":     
        raise QuitTask
    if data.startswith(b"\x1b"):        
        return ""
    return data.decode(errors="ignore").lower()


def discard_keys():
    while select.select([sys.stdin], [], [], 0)[0]:
        read_keys(0)


def wait(ms):
    end = time.perf_counter() + ms / 1000
    while (left := end - time.perf_counter()) > 0:
        read_keys(left)


def show_message(text):
    show(text + "\n\nPress SPACE to Continue...")
    discard_keys()
    while " " not in read_keys(1):
        pass


def get_response(onset):
    end = onset + RESPONSE_WINDOW_MS / 1000
    while (left := end - time.perf_counter()) > 0:
        keys = read_keys(left)
        rt = (time.perf_counter() - onset) * 1000
        for key in keys:
            if key in KEYS:
                return KEYS[key], rt
    return None, None


def run_trial(rng, condition, target, feedback):
    flankers = flankers_for(condition, target)
    side, centre = SYMBOLS[flankers], SYMBOLS[target]

    show("+")
    wait(FIXATION_MS)

    discard_keys()                      
    show(" ".join([side, side, centre, side, side]))
    response, rt = get_response(time.perf_counter())
    correct = response == target

    if feedback:
        show("Correct" if correct else "Incorrect" if response else "Too slow")
        wait(FEEDBACK_MS)

    show()
    wait(rng.uniform(*ITI_RANGE_MS))

    return {
        "condition": condition,
        "target": target,
        "flankers": flankers,
        "response": response or "",
        "correct": int(correct),
        "rt_ms": "" if rt is None else round(rt, 1),
    }


def run_task(rng, args, save):
    show_message(
        "You will see a row of five symbols.\n"
        "Respond to the arrow in the CENTRE.\n"
        "Ignore the others.\n\n"
        "Centre arrow <  press F\n"
        "Centre arrow >  press J\n\n"
        "Keep your index fingers on F and J.\n"
        "Tap the keys, do not hold them.\n"
        "Be as quick and accurate as you can."
    )

    if not args.no_practice:
        show_message("First, a short practice with feedback.")
        for number, (condition, target) in enumerate(build_block(rng, PRACTICE_REPS), 1):
            save("practice", 0, number, run_trial(rng, condition, target, True))
        show_message("Practice finished.\nThere is no feedback from here on.")

    for block in range(1, args.blocks + 1):
        for number, (condition, target) in enumerate(build_block(rng, args.reps), 1):
            save("main", block, number, run_trial(rng, condition, target, False))
        if block < args.blocks:
            show_message(f"Block {block} of {args.blocks} finished.\nTake a short break.")

    show_message("The task is finished. Thank you!")


def print_summary(rows):
    main_rows = [r for r in rows if r["phase"] == "main"]
    if not main_rows:
        print("No main trials were completed.")
        return
    means = {}
    print(f"\n{'condition':<13}{'trials':>7}{'accuracy':>10}{'mean RT':>10}")
    for condition in CONDITIONS:
        subset = [r for r in main_rows if r["condition"] == condition]
        if not subset:
            continue
        rts = [r["rt_ms"] for r in subset if r["correct"]]
        if rts:
            means[condition] = mean(rts)
        rt_text = f"{means[condition]:.0f} ms" if rts else "n/a"
        accuracy = mean(r["correct"] for r in subset)
        print(f"{condition:<13}{len(subset):>7}{accuracy:>10.1%}{rt_text:>10}")
    if "congruent" in means and "incongruent" in means:
        effect = means["incongruent"] - means["congruent"]
        print(f"\nFlanker effect (incongruent - congruent): {effect:.0f} ms")


def positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def parse_args():
    parser = argparse.ArgumentParser(description="Eriksen flanker task (terminal version)")
    parser.add_argument("participant", nargs="?", help="participant ID (asked for if omitted)")
    parser.add_argument("--blocks", type=positive_int, default=3, help="main blocks (default 3)")
    parser.add_argument("--reps", type=positive_int, default=8,
                        help="repeats of the 6 trial types per block (default 8 = 48 trials)")
    parser.add_argument("--seed", type=int, help="random seed, to reproduce a trial order")
    parser.add_argument("--no-practice", action="store_true", help="skip the practice trials")
    return parser.parse_args()


def main():
    args = parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("Run this directly in a terminal window.")
    participant = (args.participant or input("Participant ID: ")).strip()
    if not participant:
        sys.exit("A participant ID is required.")
    seed = args.seed if args.seed is not None else random.randrange(2**32)
    rng = random.Random(seed)
    started = datetime.now()

    DATA_DIR.mkdir(exist_ok=True)
    safe_id = re.sub(r"[^\w-]+", "_", participant)
    path = DATA_DIR / f"flanker_terminal_{safe_id}_{started:%Y%m%d_%H%M%S}.csv"
    rows = []
    stopped = False

    with open(path, "x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS)
        writer.writeheader()

        def save(phase, block, trial, result):
            row = {
                "participant": participant, "seed": seed,
                "started": started.isoformat(timespec="seconds"),
                "phase": phase, "block": block, "trial": trial, **result,
            }
            rows.append(row)
            writer.writerow(row)
            file.flush()           

        terminal_settings = termios.tcgetattr(sys.stdin)
        try:
            tty.setcbreak(sys.stdin) 
            sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[1m")
            run_task(rng, args, save)
        except (QuitTask, KeyboardInterrupt):
            stopped = True
        finally:
            sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
            termios.tcsetattr(sys.stdin, termios.TCSAFLUSH, terminal_settings)

    if stopped:
        print("Stopped early. Completed trials were saved.")
    print_summary(rows)
    print(f"Data: {path}")


if __name__ == "__main__":
    main()
