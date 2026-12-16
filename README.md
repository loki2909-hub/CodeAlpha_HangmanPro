# Hangman Pro

Hangman Pro is a console-based Python word game built for CodeAlpha Python Internship Task 1. It combines classic six-miss Hangman rules with difficulty levels, themed word categories, hints, scoring, player statistics, and a persistent top-10 leaderboard.

## Features

- Random word selection from curated Food, Animals, Nature, Music, Science, Places, Objects, Books, and Travel categories.
- Easy, Medium, and Hard word pools with distinct base scores and hint allowances.
- Six incorrect guesses, seven ASCII hangman stages, masked-word display, and remaining-attempt tracking.
- Input validation, duplicate-guess prevention, and a `?` hint command that reveals a letter and displays a clue.
- Score calculation based on difficulty, remaining attempts, and hints used.
- Username-based games played, wins, losses, win percentage, best score, and winning streak statistics.
- Replay flow, player stats view, and a leaderboard limited to the top 10 players.
- Separate JSON files for player statistics, scores, leaderboard data, and game history.
- Automatic data-file creation, atomic writes, and backup-and-recovery behavior for corrupted JSON.
- Standard-library implementation; no third-party packages are required.

## Requirements

- Python 3.10 or newer
- No external dependencies

## Installation

From the project directory, create and activate a virtual environment in PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

The dependency manifest is retained for reproducibility. It is currently empty of third-party packages.

## Run

From the project directory:

```powershell
python src\main.py
```

The game asks for a username, then opens the main menu. On first run it creates a `data` directory containing the JSON save files. Keep this directory to retain player progress between sessions.

## How to Play

1. Choose **Play a round** from the main menu.
2. Select Easy, Medium, or Hard, then choose a category or Random.
3. Enter one letter per guess. Correct letters appear in the word; incorrect letters use one of six attempts.
4. Enter `?` to spend a hint. A hint reveals one letter and displays a clue; the available hint count depends on difficulty.
5. Guess the word before the sixth incorrect guess to win. Your score and game result are saved automatically.
6. Choose whether to replay, view your stats, check the top 10, or quit.

Repeated guesses and invalid input do not consume an attempt.

## Difficulty

| Level | Word pool | Base score | Hints |
| --- | --- | ---: | ---: |
| Easy | Short, familiar words | 100 | 2 |
| Medium | Longer, varied words | 175 | 1 |
| Hard | Longer or less familiar words | 250 | 1 |

Each remaining attempt adds 15 points, and each used hint subtracts 20 points. A loss scores zero. Scores cannot fall below zero.

## Project Structure

```text
.gitignore
README.md
pyrightconfig.json
requirements.txt
src/
  main.py                 Console entry point
  hangman_pro/
    __init__.py           Public package exports
    game.py               Round state, guesses, hints, and win/loss rules
    interface.py          Menus, prompts, ASCII art, and console flow
    player.py             Player statistics and serialization
    scoring.py            Score calculation
    storage.py            JSON persistence and corruption recovery
    word_bank.py          Word entries, categories, and difficulty selection
tests/
  test_game.py
  test_interface.py
  test_player.py
  test_scoring.py
  test_storage.py
  test_word_bank.py
data/                     Generated JSON save files (created at runtime)
```

## Testing

Run the complete test suite from the project directory:

```powershell
python -m unittest discover -s tests -t . -v
```

The tests cover round rules, invalid and repeated input, hints, difficulty and category selection, scoring, player statistics, JSON persistence and recovery, leaderboard ordering, and a complete scripted console game.

## Screenshots

Screenshots can be added here after running the game in a terminal.
