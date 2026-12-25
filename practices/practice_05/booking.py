import sys
import tkinter as tk
from tkinter import ttk
from datetime import datetime
from threading import RLock
from uuid import uuid4

VISIT = 90
PREPARATION = 30
OCCUPIED = VISIT + PREPARATION
CLOSING = 23 * 60


def format_time(minutes):
    return f"{minutes // 60:02}:{minutes % 60:02}"


slots = {format_time(m): m for m in range(12 * 60, CLOSING - OCCUPIED + 1, 30)}


class Table:
    def __init__(self, clock=datetime.now):
        self.clock = clock
        self.lock = RLock()
        self.day = None
        self.bookings = []
        self.results = {}

    def today(self):
        now = self.clock()
        if self.day != now.date():
            self.day = now.date()
            self.bookings.clear()
            self.results.clear()
        return now.hour * 60 + now.minute

    def check(self, start, guests, now):
        if type(guests) is not int or not 1 <= guests <= 4:
            return "SIZE", "Выберите от 1 до 4 гостей"
        if start not in slots or slots[start] <= now:
            return "TIME", "Выберите будущее время с 12:00 до 21:00"
        if any(abs(slots[start] - previous) < OCCUPIED for previous in self.bookings):
            return "TAKEN", "Стол занят. Выберите другое время"
        return "OK", ""

    def available(self, guests):
        with self.lock:
            now = self.today()
            return [s for s in slots if self.check(s, guests, now)[0] == "OK"]

    def reserve(self, start, guests, key):
        with self.lock:
            now = self.today()
            if key in self.results:
                old_start, old_size, reply = self.results[key]
                if (old_start, old_size) != (start, guests):
                    return "KEY", "Создайте новый запрос"
                return reply
            reply = self.check(start, guests, now)
            if reply[0] == "OK":
                self.bookings.append(slots[start])
                end = slots[start] + VISIT
                ready = end + PREPARATION
                reply = ("OK", f"Бронь №{len(self.bookings)} · {start}–{format_time(end)} · гостей {guests}"
                         f"\nСтол готов с {format_time(ready)}")
            self.results[key] = start, guests, reply
            return reply


def refresh(event=None):
    times = table.available(int(size.get()))
    choice.configure(values=times)
    choice.set("")
    button.state(["disabled"])
    message.set("Выберите время" if times else "На сегодня свободного времени нет")


def submit():
    button.state(["disabled"])
    _, answer = table.reserve(choice.get(), int(size.get()), uuid4().hex)
    refresh()
    message.set(answer + ("\nНа сегодня мест больше нет" if not choice["values"] else ""))


if __name__ == "__main__":
    demo = "--demo" in sys.argv or "--test" in sys.argv
    table = Table(lambda: datetime.now().replace(hour=17, minute=0)) if demo else Table()
    root = tk.Tk()
    root.title("Столик на сегодня")
    panel = ttk.Frame(root, padding=24)
    panel.pack()
    clock_label = ttk.Label(panel)
    clock_label.pack()

    def tick():
        now = table.clock()
        clock_label.configure(text=("Демо · " if demo else "") + now.strftime("%d.%m.%Y   %H:%M"))
        if table.day != now.date() or (not demo and clock_label.minute != now.minute):
            refresh()
        clock_label.minute = now.minute
        root.after(1000, tick)

    ttk.Label(panel, text="Гости").pack(pady=6)
    size = ttk.Combobox(panel, values=(1, 2, 3, 4), state="readonly")
    size.current(1)
    size.pack()
    size.bind("<<ComboboxSelected>>", refresh)
    ttk.Label(panel, text="Визит 90 минут · подготовка 30 минут").pack(pady=6)
    choice = ttk.Combobox(panel, state="readonly")
    choice.pack()
    choice.bind("<<ComboboxSelected>>", lambda event: button.state(["!disabled"]))
    button = ttk.Button(panel, text="Забронировать", command=submit)
    button.pack(pady=14)
    message = tk.StringVar()
    ttk.Label(panel, textvariable=message, width=44, anchor="center").pack()
    clock_label.minute = None
    tick()
    if "--test" in sys.argv:
        from concurrent.futures import ThreadPoolExecutor
        choice.set("18:00")
        choice.event_generate("<<ComboboxSelected>>")
        button.invoke()
        assert "№1" in message.get()
        assert "19:30" in message.get() and "20:00" in message.get()
        assert "19:30" not in choice["values"] and "20:00" in choice["values"]
        size.current(3)
        size.event_generate("<<ComboboxSelected>>")
        assert not choice.get() and button.instate(["disabled"])
        choice.set("20:00")
        choice.event_generate("<<ComboboxSelected>>")
        button.invoke()
        assert "№2" in message.get() and "гостей 4" in message.get()
        assert "мест больше нет" in message.get()
        root.destroy()
        print("UI OK")
    else:
        root.mainloop()
