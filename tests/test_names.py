from gateway.names import find_names


def spans(text):
    return [text[s:e] for s, e in find_names(text)]


def test_known_full_name():
    assert spans("Write to Tendai Moyo today") == ["Tendai Moyo"]


def test_unknown_surname_after_known_first_name():
    assert spans("Write to Tendai Zimuto today") == ["Tendai Zimuto"]


def test_unknown_first_name_before_known_surname():
    assert spans("Summarise: Anesu Dube applied") == ["Anesu Dube"]


def test_sentence_initial_word_is_not_swallowed():
    assert spans("Summarise Dube's file") == ["Dube"]


def test_title_cue_catches_unseen_name():
    assert spans("Mr Chenjerai Makuvaza called") == ["Chenjerai Makuvaza"]


def test_title_itself_is_not_part_of_the_span():
    assert spans("Dear Mrs Ndlovu, hello") == ["Ndlovu"]


def test_lone_ambiguous_word_is_ignored():
    assert spans("Memory usage is high") == []
    assert spans("Privilege escalation is a common attack.") == []


def test_ambiguous_word_with_surname_is_a_name():
    assert spans("Please call Memory Ncube") == ["Memory Ncube"]


def test_surname_comma_first_name():
    assert spans("Record: Moyo, Tendai; open") == ["Moyo, Tendai"]


def test_dear_sir_is_not_a_name():
    assert spans("Dear Sir, please confirm") == []


def test_initial_and_surname():
    assert spans("Contact T. Moyo today") == ["T. Moyo"]


def test_ordinary_capitalised_phrases_are_not_names():
    assert spans("Explain the role of the Chief Executive Officer in a Rural District Council.") == []