"""Enter temporary Learner Lab credentials locally, outside chat/Git."""
import configparser
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

PROFILE = "learner-lab-ml"
root = tk.Tk()
root.title("AWS Learner Lab — local credentials")
root.geometry("600x330")
tk.Label(root, text="Start Lab → AWS Details → AWS CLI. Paste values here only.\nCredentials are saved to your .aws profile, never to this repository.", justify="left").pack(padx=18, pady=14)
entries = {}
for label, key in [("AWS access key ID", "aws_access_key_id"), ("AWS secret access key", "aws_secret_access_key"), ("AWS session token", "aws_session_token")]:
    tk.Label(root, text=label).pack(anchor="w", padx=18)
    entry = tk.Entry(root, show="*", width=80)
    entry.pack(padx=18, pady=(0, 6))
    entries[key] = entry
region = tk.StringVar(value="us-east-1")
tk.OptionMenu(root, region, "us-east-1", "us-west-2").pack()


def save():
    values = {key: entry.get().strip() for key, entry in entries.items()}
    if not all(values.values()):
        messagebox.showerror("Missing values", "All three temporary credential values are required.")
        return
    folder = Path.home() / ".aws"
    folder.mkdir(exist_ok=True)
    credentials = configparser.RawConfigParser()
    credentials.read(folder / "credentials", encoding="utf-8")
    credentials[PROFILE] = values
    with (folder / "credentials").open("w", encoding="utf-8") as stream:
        credentials.write(stream)
    config = configparser.RawConfigParser()
    config.read(folder / "config", encoding="utf-8")
    config["profile " + PROFILE] = {"region": region.get(), "output": "json"}
    with (folder / "config").open("w", encoding="utf-8") as stream:
        config.write(stream)
    messagebox.showinfo("Saved", f"Saved local profile {PROFILE}. Return to the chat and say it is configured.\nNo credentials were sent to chat or GitHub.")
    root.destroy()


tk.Button(root, text="Save local Learner Lab profile", command=save).pack(pady=12)
root.mainloop()
