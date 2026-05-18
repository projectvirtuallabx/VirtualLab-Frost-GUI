"""Frost Aura v2.0 — desktop control dashboard entry point."""

import customtkinter as ctk

from app import FrostAuraApp


def main():
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    app = FrostAuraApp()
    app.mainloop()


if __name__ == "__main__":
    main()
