from deeptutor.core.untrusted_content import TurnTrust, tool_wire_messages


def test_plain_source_is_delimited_and_native_metadata_stays_private():
    trust = TurnTrust()
    native = {
        "role": "tool",
        "name": "course_notes",
        "tool_call_id": "notes",
        "content": "mass < volume",
        "_untrusted_nonce": trust.nonce,
    }
    sent = tool_wire_messages([native])[0]
    assert sent["content"] == trust.wrap("mass < volume", "course_notes")
    assert "mass &lt; volume" in sent["content"] and "_untrusted_nonce" not in sent
    assert native["content"] == "mass < volume" and TurnTrust().nonce != trust.nonce


def test_approval_is_once_bound_to_displayed_proposal_args_and_workspace():
    trust = TurnTrust()
    args = {"preference": "Use worked examples"}
    proposal = trust.before_effect("write_memory", args, "workspace", "en")
    assert proposal["metadata"]["proposal_type"] == "MemoryProposal"
    q = proposal["pause_for_user"]["questions"][0]
    trust.decide(proposal["pause_for_user"], [{"questionId": q["id"], "text": "Approve once"}])
    assert trust.before_effect("write_memory", args, "another-workspace", "en") is not None
    assert trust.before_effect("write_memory", args, "workspace", "en") is None
    assert trust.before_effect("write_memory", args, "workspace", "en") is not None


def test_exec_approval_emits_structured_code_card_and_consumes_once():
    trust = TurnTrust()
    code = "from fractions import Fraction\nprint(Fraction(1, 11))\n"
    proposal = trust.before_effect("exec", {"code": code}, "ws-1", "zh")
    assert proposal is not None
    assert proposal["metadata"]["proposal_type"] == "tool_approval"
    q = proposal["pause_for_user"]["questions"][0]
    assert '{"code"' not in q["prompt"]
    assert q["approval"]["tool_name"] == "exec"
    assert q["approval"]["code"] == code
    assert q["approval"]["code_language"] == "python"
    assert q["approval"]["approve_label"] == "同意本次操作"

    trust.register_pending_exec(
        q["id"],
        tool_name="exec",
        canonical="exec",
        exec_args={"code": code},
        workspace="ws-1",
        signature=proposal["_approval_signature"],
    )
    trust.decide(
        proposal["pause_for_user"],
        [{"questionId": q["id"], "text": "同意本次操作"}],
    )
    # Wrong workspace is rejected; matching workspace consumes exactly once
    assert trust.consume_approved_exec("ws-other") is None
    # Re-approve and consume in matching workspace
    proposal2 = trust.before_effect("exec", {"code": code}, "ws-1", "zh")
    assert proposal2 is None  # already approved once from decide() above

    # Now exhausted -> requires fresh approval
    proposal3 = trust.before_effect("exec", {"code": code}, "ws-1", "zh")
    assert proposal3 is not None
    q3 = proposal3["pause_for_user"]["questions"][0]
    trust.register_pending_exec(
        q3["id"],
        tool_name="exec",
        canonical="exec",
        exec_args={"code": code},
        workspace="ws-1",
        signature=proposal3["_approval_signature"],
    )
    trust.decide(
        proposal3["pause_for_user"],
        [{"questionId": q3["id"], "text": "同意本次操作"}],
    )
    consumed = trust.consume_approved_exec("ws-1")
    assert consumed is not None and consumed["tool_name"] == "exec"
    assert trust.consume_approved_exec("ws-1") is None


def test_trusted_internal_tools_do_not_falsely_taint_turn():
    from deeptutor.runtime.agentic.tool_dispatch import is_trusted_internal_output_tool

    assert is_trusted_internal_output_tool("ask_user") is True
    assert is_trusted_internal_output_tool("mastery_status") is True
    assert is_trusted_internal_output_tool("kb_files") is False
    assert is_trusted_internal_output_tool("web_fetch") is False
    assert is_trusted_internal_output_tool("rag") is False
