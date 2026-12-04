# Warlords 2 comp game features (legacy)

Find how each in-game feature affects player win rate from Mongo-exported comp games.

## Data

- 1818 comp games from the Warlords 2 server.

## Features

- seconds_in_combat, seconds_in_respawn, flag_captures, flag_returns
- damage/healing on carrier (totals and per-life arrays)
- kills, assists, deaths, damage, healing, absorbed

## Transformed features

- average_respawn_time, average_dhp, kda, ka

## Target

- Win rate from wins / plays per player.

## Results

- [All Data](results/players-.md)
- [No Mercy](results/players-no_mercy.md)

## Layout

- `game_based/` — notebooks and parsers
- `data/` — aggregated player JSON exports
- `results/` — markdown summaries
