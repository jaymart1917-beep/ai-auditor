from phase3.draw import order


def test_draw_is_repeatable_drops_used_companies_and_counts_each_company_once():
    companies = [{"cik_str": n, "ticker": f"T{n}", "title": str(n)} for n in range(50)]
    companies.append({"cik_str": 3, "ticker": "T3-B", "title": "3"})
    a = order(companies, {7})
    assert a == order(list(companies), {7}) and len(a) == 49
    assert all(c["cik_str"] != 7 for c in a) and a != order(companies, {7}, "another seed")
