from scripts.collect_wyscout_first5 import first5_goal_label

def event(sec, period="1H", tags=(101,)):
    return {"eventSec":sec,"matchPeriod":period,"tags":[{"id":x} for x in tags]}

def test_goal_in_first_five_minutes_counts():
    assert first5_goal_label([event(299.9)]) == 1
    assert first5_goal_label([event(300)]) == 1

def test_goal_after_five_minutes_does_not_count():
    assert first5_goal_label([event(301)]) == 0

def test_second_half_goal_does_not_count():
    assert first5_goal_label([event(30,period="2H")]) == 0

def test_own_goal_is_a_goal():
    assert first5_goal_label([event(120,tags=(102,))]) == 1

def test_non_goal_event_does_not_count():
    assert first5_goal_label([event(100,tags=(1801,))]) == 0
