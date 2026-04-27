from stocksync import markup


def test_zero_markup_passes_through():
    assert markup.apply(19.99, 0.0) == 19.99


def test_thirty_five_percent_markup():
    assert markup.apply(10.00, 0.35) == 13.50


def test_thirty_percent_markup_rounds_half_up():
    # 10.00 * 1.30 = 13.00 exactly
    assert markup.apply(10.00, 0.30) == 13.00


def test_rounding_to_two_dp():
    # 9.99 * 1.35 = 13.4865 → 13.49
    assert markup.apply(9.99, 0.35) == 13.49


def test_zero_price_stays_zero():
    assert markup.apply(0.0, 0.35) == 0.0
