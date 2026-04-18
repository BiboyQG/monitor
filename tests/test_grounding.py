from monitor.agent_s.grounding import parse_grounding_point_response


def test_parse_grounding_point_response_strict_json() -> None:
    point = parse_grounding_point_response('{"x": 799, "y": 690}')
    assert point.x == 799
    assert point.y == 690


def test_parse_grounding_point_response_falls_back_to_two_numbers() -> None:
    point = parse_grounding_point_response('{"x": \n799, 690}')
    assert point.x == 799
    assert point.y == 690
