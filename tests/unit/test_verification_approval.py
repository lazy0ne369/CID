from investigator.verification.approval import request_approval


def test_decline_leaves_not_run() -> None:
    assert (
        request_approval(interactive=True, approved_flag=False, prompt=lambda _: "n")
        is None
    )


def test_noninteractive_without_approve_flag_leaves_not_run() -> None:
    assert request_approval(interactive=False, approved_flag=False) is None


def test_noninteractive_approval_is_explicit() -> None:
    assert request_approval(interactive=False, approved_flag=True) == "flag"
