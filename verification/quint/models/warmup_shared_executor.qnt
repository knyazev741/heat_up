// LOGIC_SPEC v1.1 I01–I24: work priority, immutable intents, UNKNOWN and YIELD.
module warmup_shared_executor {
  type WorkMode = no_work | exclusive | passive_shared
  type Executor = idle | work | background
  type ActionClass =
    | no_background | bg_read | bg_reaction | bg_post_comment | bg_bot_button
    | bg_free_chat | bg_private | bg_dialog_turn
  type Outcome =
    | no_outcome | succeeded | failed | unknown
    | reconciled_success | reconciled_failed | yielded
  type Event =
    | event_init | event_attach | event_detach | event_work_enqueue | event_work_submit
    | event_work_complete | event_work_unknown | event_work_reconcile
    | event_bg_enqueue | event_bg_submit | event_bg_complete | event_unknown
    | event_unknown_reject | event_reconcile | event_yield | event_replan | event_forbidden

  var workMode: WorkMode
  var executor: Executor
  var workPending: bool
  var workOutcome: Outcome
  var workRequestId: int
  var workTaskId: int
  var workSubmitCount: int
  var backgroundPending: bool
  var backgroundClass: ActionClass
  var backgroundOutcome: Outcome
  var backgroundRequestId: int
  var backgroundTaskId: int
  var backgroundSubmitCount: int
  var backgroundFresh: bool
  var nextIntentId: int
  var lastEvent: Event
  var previousEvent: Event
  var beforePreviousEvent: Event
  var lastEventRequestId: int
  var lastCompletedBackgroundId: int
  var lastYieldRequestId: int
  var lastReconcileRequestId: int
  var lastWorkReconcileRequestId: int
  var rejectedClasses: Set[ActionClass]

  val allowed_shared = Set(bg_read, bg_reaction, bg_post_comment, bg_bot_button)
  val forbidden_shared = Set(bg_free_chat, bg_private, bg_dialog_turn)

  def allowed(mode, class) = mode == passive_shared and allowed_shared.contains(class)

  action keep_mode = all {
    workMode' = workMode,
    executor' = executor,
  }

  action keep_work_intent = all {
    workPending' = workPending,
    workOutcome' = workOutcome,
    workRequestId' = workRequestId,
    workTaskId' = workTaskId,
    workSubmitCount' = workSubmitCount,
  }

  action keep_background = all {
    backgroundPending' = backgroundPending,
    backgroundClass' = backgroundClass,
    backgroundOutcome' = backgroundOutcome,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
  }

  action keep_history = all {
    nextIntentId' = nextIntentId,
    lastEventRequestId' = lastEventRequestId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action init = all {
    workMode' = no_work,
    executor' = idle,
    workPending' = false,
    workOutcome' = no_outcome,
    workRequestId' = 0,
    workTaskId' = 0,
    workSubmitCount' = 0,
    backgroundPending' = false,
    backgroundClass' = no_background,
    backgroundOutcome' = no_outcome,
    backgroundRequestId' = 0,
    backgroundTaskId' = 0,
    backgroundSubmitCount' = 0,
    backgroundFresh' = true,
    nextIntentId' = 0,
    lastEvent' = event_init,
    previousEvent' = event_init,
    beforePreviousEvent' = event_init,
    lastEventRequestId' = 0,
    lastCompletedBackgroundId' = 0,
    lastYieldRequestId' = 0,
    lastReconcileRequestId' = 0,
    lastWorkReconcileRequestId' = 0,
    rejectedClasses' = Set(),
  }

  action attach_exclusive = all {
    workMode == no_work,
    executor == idle,
    workMode' = exclusive,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_attach,
    executor' = executor,
    keep_work_intent,
    keep_background,
    keep_history,
  }

  action attach_shared = all {
    workMode == no_work,
    executor == idle,
    workMode' = passive_shared,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_attach,
    executor' = executor,
    keep_work_intent,
    keep_background,
    keep_history,
  }

  action detach_work = all {
    workMode != no_work,
    executor == idle,
    not(workPending),
    workOutcome != unknown,
    backgroundOutcome != unknown,
    workMode' = no_work,
    executor' = executor,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_detach,
    workPending' = false,
    workOutcome' = no_outcome,
    workRequestId' = 0,
    workTaskId' = 0,
    workSubmitCount' = 0,
    backgroundPending' = false,
    backgroundClass' = no_background,
    backgroundOutcome' = backgroundOutcome,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
    keep_history,
  }

  action enqueue_work = all {
    workMode != no_work,
    not(workPending),
    workOutcome != unknown,
    workPending' = true,
    workOutcome' = no_outcome,
    workRequestId' = nextIntentId + 1,
    workTaskId' = 0,
    workSubmitCount' = 0,
    nextIntentId' = nextIntentId + 1,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_work_enqueue,
    lastEventRequestId' = nextIntentId + 1,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = if (backgroundPending) backgroundRequestId else lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
    workMode' = workMode,
    executor' = executor,
    backgroundPending' = false,
    backgroundClass' = backgroundClass,
    backgroundOutcome' = if (backgroundPending) yielded else backgroundOutcome,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = if (backgroundPending) false else backgroundFresh,
  }

  action submit_work = all {
    workMode != no_work,
    workPending,
    workOutcome == no_outcome,
    workSubmitCount == 0,
    workRequestId > 0,
    executor == idle,
    workPending' = false,
    executor' = work,
    workTaskId' = workRequestId,
    workSubmitCount' = 1,
    workOutcome' = workOutcome,
    workRequestId' = workRequestId,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_work_submit,
    lastEventRequestId' = workRequestId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
    nextIntentId' = nextIntentId,
    keep_background,
  }

  action complete_work_success = all {
    executor == work,
    executor' = idle,
    workOutcome' = succeeded,
    workPending' = workPending,
    workRequestId' = workRequestId,
    workTaskId' = workTaskId,
    workSubmitCount' = workSubmitCount,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_work_complete,
    keep_background,
    keep_history,
  }

  action complete_work_failure = all {
    executor == work,
    executor' = idle,
    workOutcome' = failed,
    workPending' = workPending,
    workRequestId' = workRequestId,
    workTaskId' = workTaskId,
    workSubmitCount' = workSubmitCount,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_work_complete,
    keep_background,
    keep_history,
  }

  action lose_work_outcome = all {
    executor == work,
    workSubmitCount == 1,
    executor' = idle,
    workOutcome' = unknown,
    workPending' = false,
    workRequestId' = workRequestId,
    workTaskId' = workTaskId,
    workSubmitCount' = workSubmitCount,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_work_unknown,
    keep_background,
    keep_history,
  }

  action reject_new_work_while_unknown = all {
    workOutcome == unknown,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_unknown_reject,
    lastEventRequestId' = workRequestId,
    workPending' = false,
    workOutcome' = workOutcome,
    workRequestId' = workRequestId,
    workTaskId' = workTaskId,
    workSubmitCount' = workSubmitCount,
    keep_mode,
    keep_background,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action reconcile_work_success = all {
    workOutcome == unknown,
    workSubmitCount == 1,
    workTaskId == workRequestId,
    workOutcome' = reconciled_success,
    lastWorkReconcileRequestId' = workRequestId,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_work_reconcile,
    lastEventRequestId' = workRequestId,
    workPending' = workPending,
    workRequestId' = workRequestId,
    workTaskId' = workTaskId,
    workSubmitCount' = workSubmitCount,
    keep_mode,
    keep_background,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action reconcile_work_failure = all {
    workOutcome == unknown,
    workSubmitCount == 1,
    workTaskId == workRequestId,
    workOutcome' = reconciled_failed,
    lastWorkReconcileRequestId' = workRequestId,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_work_reconcile,
    lastEventRequestId' = workRequestId,
    workPending' = workPending,
    workRequestId' = workRequestId,
    workTaskId' = workTaskId,
    workSubmitCount' = workSubmitCount,
    keep_mode,
    keep_background,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action refresh_background_snapshot = all {
    backgroundOutcome == yielded,
    executor == idle,
    not(workPending),
    backgroundOutcome' = no_outcome,
    backgroundFresh' = true,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_replan,
    lastEventRequestId' = lastYieldRequestId,
    backgroundPending' = backgroundPending,
    backgroundClass' = backgroundClass,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    keep_mode,
    keep_work_intent,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action enqueue_background =
    nondet cls = oneOf(allowed_shared)
    all {
      allowed(workMode, cls),
      executor != background,
      executor != work,
      not(workPending),
      not(backgroundPending),
      backgroundOutcome != unknown,
      backgroundFresh,
      backgroundPending' = true,
      backgroundClass' = cls,
      backgroundOutcome' = no_outcome,
      backgroundRequestId' = nextIntentId + 1,
      backgroundTaskId' = 0,
      backgroundSubmitCount' = 0,
      backgroundFresh' = backgroundFresh,
      nextIntentId' = nextIntentId + 1,
      beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_bg_enqueue,
      lastEventRequestId' = nextIntentId + 1,
      lastCompletedBackgroundId' = lastCompletedBackgroundId,
      lastYieldRequestId' = lastYieldRequestId,
      lastReconcileRequestId' = lastReconcileRequestId,
      lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
      rejectedClasses' = rejectedClasses,
      keep_mode,
      keep_work_intent,
    }

  action submit_background = all {
    backgroundPending,
    backgroundOutcome == no_outcome,
    backgroundSubmitCount == 0,
    backgroundRequestId > 0,
    backgroundFresh,
    allowed(workMode, backgroundClass),
    executor == idle,
    not(workPending),
    backgroundPending' = false,
    executor' = background,
    backgroundTaskId' = backgroundRequestId,
    backgroundSubmitCount' = 1,
    backgroundOutcome' = backgroundOutcome,
    backgroundClass' = backgroundClass,
    backgroundRequestId' = backgroundRequestId,
    backgroundFresh' = backgroundFresh,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_bg_submit,
    lastEventRequestId' = backgroundRequestId,
    keep_work_intent,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action complete_background_success = all {
    executor == background,
    backgroundOutcome' = succeeded,
    executor' = idle,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_bg_complete,
    lastCompletedBackgroundId' = backgroundRequestId,
    backgroundPending' = backgroundPending,
    backgroundClass' = backgroundClass,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
    keep_work_intent,
    nextIntentId' = nextIntentId,
    lastEventRequestId' = lastEventRequestId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action complete_background_failure = all {
    executor == background,
    backgroundOutcome' = failed,
    executor' = idle,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_bg_complete,
    backgroundPending' = backgroundPending,
    backgroundClass' = backgroundClass,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
    keep_work_intent,
    keep_history,
  }

  action lose_background_outcome = all {
    executor == background,
    backgroundSubmitCount == 1,
    backgroundOutcome' = unknown,
    executor' = idle,
    workMode' = workMode,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_unknown,
    backgroundPending' = false,
    backgroundClass' = backgroundClass,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
    keep_work_intent,
    keep_history,
  }

  action reject_new_background_while_unknown = all {
    backgroundOutcome == unknown,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_unknown_reject,
    lastEventRequestId' = backgroundRequestId,
    backgroundPending' = false,
    backgroundClass' = backgroundClass,
    backgroundOutcome' = backgroundOutcome,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
    keep_mode,
    keep_work_intent,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action reconcile_background_success = all {
    backgroundOutcome == unknown,
    backgroundSubmitCount == 1,
    backgroundTaskId == backgroundRequestId,
    backgroundOutcome' = reconciled_success,
    lastReconcileRequestId' = backgroundRequestId,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_reconcile,
    lastEventRequestId' = backgroundRequestId,
    backgroundPending' = backgroundPending,
    backgroundClass' = backgroundClass,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
    keep_mode,
    keep_work_intent,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action reconcile_background_failure = all {
    backgroundOutcome == unknown,
    backgroundSubmitCount == 1,
    backgroundTaskId == backgroundRequestId,
    backgroundOutcome' = reconciled_failed,
    lastReconcileRequestId' = backgroundRequestId,
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_reconcile,
    lastEventRequestId' = backgroundRequestId,
    backgroundPending' = backgroundPending,
    backgroundClass' = backgroundClass,
    backgroundRequestId' = backgroundRequestId,
    backgroundTaskId' = backgroundTaskId,
    backgroundSubmitCount' = backgroundSubmitCount,
    backgroundFresh' = backgroundFresh,
    keep_mode,
    keep_work_intent,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
    rejectedClasses' = rejectedClasses,
  }

  action reject_free_chat = all {
    not(allowed(workMode, bg_free_chat)),
    rejectedClasses' = rejectedClasses.union(Set(bg_free_chat)),
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_forbidden,
    lastEventRequestId' = 0,
    keep_mode,
    keep_work_intent,
    keep_background,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
  }

  action reject_private = all {
    not(allowed(workMode, bg_private)),
    rejectedClasses' = rejectedClasses.union(Set(bg_private)),
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_forbidden,
    lastEventRequestId' = 0,
    keep_mode,
    keep_work_intent,
    keep_background,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
  }

  action reject_dialog_turn = all {
    not(allowed(workMode, bg_dialog_turn)),
    rejectedClasses' = rejectedClasses.union(Set(bg_dialog_turn)),
    beforePreviousEvent' = previousEvent,
    previousEvent' = lastEvent,
    lastEvent' = event_forbidden,
    lastEventRequestId' = 0,
    keep_mode,
    keep_work_intent,
    keep_background,
    nextIntentId' = nextIntentId,
    lastCompletedBackgroundId' = lastCompletedBackgroundId,
    lastYieldRequestId' = lastYieldRequestId,
    lastReconcileRequestId' = lastReconcileRequestId,
    lastWorkReconcileRequestId' = lastWorkReconcileRequestId,
  }

  action tick = all {
    lastEvent' = lastEvent,
    previousEvent' = previousEvent,
    beforePreviousEvent' = beforePreviousEvent,
    keep_mode,
    keep_work_intent,
    keep_background,
    keep_history,
  }

  action step = any {
    attach_exclusive,
    attach_shared,
    detach_work,
    enqueue_work,
    submit_work,
    complete_work_success,
    complete_work_failure,
    lose_work_outcome,
    reject_new_work_while_unknown,
    reconcile_work_success,
    reconcile_work_failure,
    refresh_background_snapshot,
    enqueue_background,
    submit_background,
    complete_background_success,
    complete_background_failure,
    lose_background_outcome,
    reject_new_background_while_unknown,
    reconcile_background_success,
    reconcile_background_failure,
    reject_free_chat,
    reject_private,
    reject_dialog_turn,
    tick,
  }

  val inv_background_only_allowed =
    (executor == background) implies allowed(workMode, backgroundClass)
  val inv_single_background_submission =
    backgroundSubmitCount >= 0 and backgroundSubmitCount <= 1
  val inv_single_work_submission = workSubmitCount >= 0 and workSubmitCount <= 1
  val inv_background_task_identity =
    (backgroundSubmitCount == 1) implies backgroundTaskId == backgroundRequestId
  val inv_work_task_identity = (workSubmitCount == 1) implies workTaskId == workRequestId
  val inv_unknown_background_stable =
    (backgroundOutcome == unknown) implies
      (backgroundSubmitCount == 1 and backgroundTaskId == backgroundRequestId and not(backgroundPending))
  val inv_unknown_work_stable =
    (workOutcome == unknown) implies
      (workSubmitCount == 1 and workTaskId == workRequestId and not(workPending))
  val inv_pending_background_fresh_and_allowed =
    backgroundPending implies (backgroundFresh and allowed(workMode, backgroundClass))
  val inv_no_pending_background_during_work =
    (workPending or executor == work) implies not(backgroundPending)
  val inv_yielded_unsubmitted_and_stale =
    (backgroundOutcome == yielded) implies
      (backgroundSubmitCount == 0 and not(backgroundPending) and not(backgroundFresh))
  val inv_reconciled_background_identity =
    (lastEvent == event_reconcile) implies lastReconcileRequestId == backgroundRequestId
  val inv_reconciled_work_identity =
    (lastEvent == event_work_reconcile) implies lastWorkReconcileRequestId == workRequestId
  val inv_executor_matches_work_mode = (executor == work) implies workMode != no_work
  val inv_all =
    inv_background_only_allowed and inv_single_background_submission and inv_single_work_submission
    and inv_background_task_identity and inv_work_task_identity
    and inv_unknown_background_stable and inv_unknown_work_stable
    and inv_pending_background_fresh_and_allowed and inv_no_pending_background_during_work
    and inv_yielded_unsubmitted_and_stale and inv_reconciled_background_identity
    and inv_reconciled_work_identity and inv_executor_matches_work_mode

  // Reachability witnesses, not invariants.
  val reach_shared_comment = executor == background and backgroundClass == bg_post_comment
  val reach_work_waiting_during_background = workPending and executor == background
  val reach_work_after_background =
    lastEvent == event_work_submit and previousEvent == event_work_enqueue
    and beforePreviousEvent == event_bg_complete and lastCompletedBackgroundId > 0
    and workTaskId == workRequestId and backgroundOutcome == succeeded
  val reach_unknown = backgroundOutcome == unknown and backgroundSubmitCount == 1
  val reach_unknown_retry_rejected =
    lastEvent == event_unknown_reject and backgroundOutcome == unknown
    and lastEventRequestId == backgroundRequestId
  val reach_reconciled =
    lastEvent == event_reconcile and backgroundOutcome == reconciled_success
    and lastReconcileRequestId == backgroundRequestId
  val reach_detach = lastEvent == event_detach and previousEvent == event_reconcile and workMode == no_work and lastReconcileRequestId > 0
  val reach_work_unknown = workOutcome == unknown and workSubmitCount == 1
  val reach_work_reconciled =
    lastEvent == event_work_reconcile and workOutcome == reconciled_success
    and lastWorkReconcileRequestId == workRequestId
  val reach_yield = backgroundOutcome == yielded and backgroundSubmitCount == 0 and not(backgroundFresh)
  val reach_replan_new_intent =
    lastEvent == event_bg_enqueue and lastYieldRequestId > 0
    and backgroundRequestId > lastYieldRequestId and backgroundFresh
  val reach_forbidden_free_chat = rejectedClasses.contains(bg_free_chat)
  val reach_forbidden_private = rejectedClasses.contains(bg_private)
  val reach_forbidden_dialog = rejectedClasses.contains(bg_dialog_turn)
}
