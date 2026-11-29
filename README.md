# Sanskari Gyanshal Quiz

Personal Telegram quiz platform (**Creator Bot** + **Runner Bot** + **MongoDB**) configured for owner control (`OWNER_ID`), zero payment prompts, full unlocked features, and automatic cleanup of quiz/temp files after quizzes finish.

## Quick Setup
1. Extract the zip and upload to GitHub (`isurajsethh`).
2. Host on **Render** and set Environment Variables:
   - `API_ID`
   - `API_HASH`
   - `CREATOR_BOT_TOKEN`
   - `RUNNER_BOT_TOKEN`
   - `MONGODB_URI`
   - `MONGODB_DB_NAME` (e.g. `sanskari_gyanshal_quiz`)
   - `OWNER_ID` (`8283878643`)
3. Run `python run.py` (or `web: python run.py` via `Procfile`).
