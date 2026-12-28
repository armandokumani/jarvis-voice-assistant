from datetime import date, timedelta

from jarvis.tools import vault


def test_remember_goes_to_memory_and_is_readable(tmp_vault):
    vault.remember("my thesis checkpoint is December 18")
    assert "my thesis checkpoint is December 18" in vault.memory_text()
    assert (tmp_vault / "Jarvis" / "Memory.md").exists()


def test_forget_removes_the_closest_fact():
    vault.remember("my exam is on Monday")
    vault.remember("I like tea")
    vault.forget("exam monday")
    assert "exam" not in vault.memory_text()
    assert "tea" in vault.memory_text()


def test_add_task_uses_obsidian_tasks_format(tmp_vault):
    vault.add_task("submit VR report", "friday")
    line = (tmp_vault / "Tasks.md").read_text(encoding="utf-8").splitlines()[-1]
    assert line.startswith("- [ ] submit VR report 📅 ")
    due = date.fromisoformat(line.split("📅 ")[1])
    assert due.weekday() == 4 and 0 < (due - date.today()).days <= 7


def test_list_and_complete_tasks():
    vault.add_task("buy milk", "today")
    vault.add_task("someday thing")
    assert "buy milk" in vault.list_tasks("today")
    assert "someday thing" not in vault.list_tasks("week")
    assert "someday thing" in vault.list_tasks("all")
    vault.complete_task("milk")
    assert "buy milk" not in vault.list_tasks("all")


def test_overdue_tasks_show_up_today(tmp_vault):
    old = (date.today() - timedelta(days=3)).isoformat()
    vault.vault()
    (tmp_vault / "Tasks.md").write_text(f"# Tasks\n\n- [ ] late thing 📅 {old}\n", encoding="utf-8")
    assert "overdue" in vault.list_tasks("today")


def test_add_note_goes_to_daily_note(tmp_vault):
    vault.add_note("idea for the VR project")
    note = tmp_vault / "Daily" / f"{date.today().isoformat()}.md"
    assert "idea for the VR project" in note.read_text(encoding="utf-8")
