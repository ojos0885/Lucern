from deeptutor.services.model_router.policy import ModelReference, ModelRouter, Strategy, Tier


def test_sticky_cooldown_expiry_permissions_and_local():
    t = [1.0]
    router = ModelRouter(clock=lambda: t[0], capacity=12)
    main = ModelReference("a", "main", Tier.BALANCED)
    peer = ModelReference("b", "peer", Tier.BALANCED)
    local = ModelReference("c", "local", Tier.LOCAL, local=True)

    def plan(owner="one", level=0, choices=(main, peer, local)):
        return router.plan(
            owner=owner,
            session_id="session",
            task="chat",
            strategy=Strategy.SMART_SAVER,
            primary=main,
            candidates=choices,
            budget_level=level,
        )

    router.succeeded("one", "session", Tier.BALANCED, peer)
    assert plan().attempts[0] == peer and plan("two").attempts[0] == main
    router.transient_failure("one", "b", retry_after=8)
    assert peer not in plan().attempts
    assert peer in plan("two").attempts
    t[0] += 9
    assert plan().attempts[0] == peer
    assert peer not in plan(choices=(main,)).attempts
    t[0] += 300
    assert plan().attempts[0] == main
    assert plan(level=3).attempts == (local,)
    assert plan(level=3, choices=(main,)).reason == "budget_exceeded"
