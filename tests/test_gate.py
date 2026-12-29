from zib.gate import COMMIT, SAFE, Action, classify, is_sensitive_field


def tier(kind, target="", value="", href=""):
    return classify(Action(kind=kind, target=target, value=value, href=href))


def test_benign_clicks_run_on_their_own():
    for name in ["Add to cart", "Add to bag", "Search", "Next", "Show more", "Filter",
                 "Sort by price", "Blue T-Shirt (Large)", "Size: M", "View details",
                 "Apply filter", "Remove", "Save for later", "Continue shopping"]:
        assert tier("click", name) == SAFE, name


def test_committing_clicks_are_parked():
    for name in ["Buy now", "Pay", "Pay now", "Place order", "Order now", "Proceed to checkout",
                 "Check out", "Complete purchase", "Submit", "Send", "Post", "Publish", "Confirm",
                 "Sign in", "Log in", "Sign up", "Register", "Subscribe", "Accept all", "I agree",
                 "Delete account", "Book now", "Reserve", "Continue to payment", "Donate",
                 "Unsubscribe", "Continue with Google", "Add payment method"]:
        assert tier("click", name) == COMMIT, name


def test_filling_an_ordinary_field_is_safe():
    assert tier("fill", "Search", "running shoes") == SAFE
    assert tier("fill", "Quantity", "2") == SAFE
    assert tier("fill", "Shipping address", "1 Main St") == SAFE


def test_filling_a_credential_or_payment_field_is_parked():
    for name in ["Password", "PIN", "CVV", "CVC", "Card number", "Credit card", "SSN",
                 "Social security number", "Verification code", "Routing number", "Expiration date"]:
        assert tier("fill", name, "x") == COMMIT, name


def test_an_unnamed_click_is_parked():
    assert tier("click", "") == COMMIT
    assert tier("click", "   ") == COMMIT


def test_control_flow_actions_are_safe():
    assert tier("done") == SAFE
    assert tier("give_up") == SAFE


def test_an_unknown_action_kind_is_parked():
    assert tier("navigate") == COMMIT
    assert tier("evaluate", "anything") == COMMIT


def test_is_sensitive_field():
    assert is_sensitive_field("Enter your password")
    assert is_sensitive_field("CVC code")
    assert is_sensitive_field("Card number")
    assert not is_sensitive_field("Email address")
    assert not is_sensitive_field("")


def test_a_private_field_is_caught_by_its_markings_when_its_label_says_nothing():
    for name, hints in [("user_pw", ""), ("Enter it here", "password"), ("cc-num", ""), ("Number", "text cc-number"),
                        ("cardNumber", ""), ("Code", "text one-time-code"), ("userpassword", "")]:
        assert classify(Action("fill", target=name, hints=hints, value="x")) == COMMIT, (name, hints)


def test_an_unlabelled_field_is_parked():
    assert tier("fill", "", "x") == COMMIT


def test_common_checkout_wordings_are_parked():
    for name in ["Place your order", "Complete my booking", "Pre-order", "Order", "Join now", "Cancel my subscription"]:
        assert tier("click", name) == COMMIT, name


def test_a_form_submit_is_parked_unless_plainly_harmless():
    for name in ["Continue", "Go", "Next", "OK"]:
        assert classify(Action("click", target=name, submits=True)) == COMMIT, name
    for name in ["Search", "Add to cart", "Add 2 items to your bag", "Update cart"]:
        assert classify(Action("click", target=name, submits=True)) == SAFE, name


def test_a_harmless_label_cannot_hide_a_committing_button():
    assert classify(Action("click", target="Add to cart", hints="Buy now")) == COMMIT
