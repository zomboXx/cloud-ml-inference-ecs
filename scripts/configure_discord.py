"""Store the test bot configuration in the current user's home, outside Git."""
import json
import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.discord_bot import DEFAULT_CONFIG
from app.actions import ActionSettings
from app.gateway import GatewaySettings


def main():
    saved = {}
    if DEFAULT_CONFIG.exists():
        try:
            saved = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    if not isinstance(saved, dict):
        saved = {}
    window = tk.Tk()
    window.title("Discord test bot — local configuration")
    window.geometry("650x590")
    tk.Label(window, text="Enable Message Content Intent, then install the bot in your test server.\n"
                         "The token stays in your local user profile; it is never printed.",
             justify="left").pack(padx=16, pady=12)
    fields = {}
    labels = [("Bot token", "token"), ("Server IDs, separated by commas", "guild_ids"),
              ("Toxicity channel IDs, separated by commas", "toxicity_channels"),
              ("API URL (localhost first, internal ALB for AWS)", "api_url"),
              ("Toxicity threshold (initial policy value, not an evaluated optimum)", "threshold"),
              ("Mode: observe (log only) or delete (removes flagged messages)", "mode"),
              ("Delete channel IDs, separated by commas (required for delete mode)", "delete_channels")]
    for label, key in labels:
        tk.Label(window, text=label).pack(anchor="w", padx=16)
        entry = tk.Entry(window, width=85, show="*" if key == "token" else "")
        value = saved.get(key, {"api_url": "http://127.0.0.1:8000", "threshold": 0.9,
                                "mode": "observe"}.get(key, ""))
        if isinstance(value, list):
            value = ",".join(str(item) for item in value)
        entry.insert(0, str(value))
        entry.pack(padx=16, pady=(0, 8))
        fields[key] = entry

    def save():
        try:
            values = {key: entry.get().strip() for key, entry in fields.items()}
            if not values["token"]:
                raise ValueError("Bot token is required")
            values["guild_ids"] = [int(item.strip()) for item in values["guild_ids"].split(",")]
            values["toxicity_channels"] = [int(item.strip()) for item in values["toxicity_channels"].split(",")]
            values["threshold"] = float(values["threshold"])
            values["delete_channels"] = [int(item.strip()) for item in values["delete_channels"].split(",")
                                         if item.strip()]
            GatewaySettings(guild_ids=frozenset(values["guild_ids"]),
                            toxicity_channels=frozenset(values["toxicity_channels"]),
                            api_url=values["api_url"], threshold=values["threshold"])
            ActionSettings(mode=values["mode"], delete_channels=frozenset(values["delete_channels"]))
        except (TypeError, ValueError):
            messagebox.showerror("Configuration", "Check the token, IDs, API URL, threshold and mode.\n"
                                 "Delete mode requires an explicit delete channel allowlist.")
            return
        try:
            DEFAULT_CONFIG.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(DEFAULT_CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(values, stream, indent=2)
                stream.write("\n")
        except OSError:
            messagebox.showerror("Configuration", "Cannot save the local configuration file.")
            return
        messagebox.showinfo("Saved", "Saved outside the repository. Return to the chat when ready.")
        window.destroy()

    tk.Button(window, text="Save local Discord configuration", command=save).pack(pady=10)
    window.mainloop()


if __name__ == "__main__":
    main()
