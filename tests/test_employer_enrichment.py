from bronze.employer_enrichment import parse_employer_industries


def test_parse_single_industry():
    html = """
    <div data-qa="company-info-industries">
      <div data-qa="cell">
        <div data-qa="cell-text-content">Retail</div>
        <div data-qa="cell-text-content">Career fields</div>
      </div>
    </div>
    """
    assert parse_employer_industries(html) == ["Retail"]


def test_parse_multiple_industries_and_deduplicate():
    html = """
    <div data-qa="company-info-industries">
      <div data-qa="cell">
        <div data-qa="cell-text-content">Retail</div>
        <div data-qa="cell-text-content">Career fields</div>
      </div>
      <div data-qa="cell">
        <div data-qa="cell-text-content">Information Technology</div>
        <div data-qa="cell-text-content">Career fields</div>
      </div>
      <div data-qa="cell">
        <div data-qa="cell-text-content">Retail</div>
        <div data-qa="cell-text-content">Career fields</div>
      </div>
    </div>
    """
    assert parse_employer_industries(html) == [
        "Retail",
        "Information Technology",
    ]


def test_parse_missing_section():
    assert parse_employer_industries("<html><body></body></html>") == []
