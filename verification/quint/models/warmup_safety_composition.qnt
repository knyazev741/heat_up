// LOGIC_SPEC v1.1 C02–C06/I01–I24: health + fence + racing work + executor + AI.
module warmup_safety_composition {
  type Health = healthy | terminal
  type BackgroundState = bg_idle | bg_draft | bg_submitted | bg_done | bg_rejected
  type WriterState = writer_idle | writer_planned | writer_ready | writer_submitted | writer_done | writer_rejected
  type Event = event_init | event_handoff_begin | event_handoff_commit | event_plan | event_writer_ready | event_submit | event_complete | event_terminal | event_detach | event_replan | event_reject

  var health: Health
  var activeWorkId: int
  var handoffInFlight: int
  var workFence: int
  var actionFence: int
  var submittedFence: int
  var workPending: bool
  var runningWork: bool
  var backgroundState: BackgroundState
  var writerState: WriterState
  var writerEvidence: bool
  var ksGoCalls: int
  var previousKsGoCalls: int
  var lastEvent: Event
  var lastEventHealth: Health
  var staleRejected: bool
  var plannerTextRejected: bool
  var handoffRejectCount: int

  action keep_work = all {
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
  }

  action keep_states = all {
    backgroundState' = backgroundState,
    writerState' = writerState,
    writerEvidence' = writerEvidence,
  }

  action keep_evidence = all {
    staleRejected' = staleRejected,
    plannerTextRejected' = plannerTextRejected,
    handoffRejectCount' = handoffRejectCount,
  }

  action keep_call_health = all {
    lastEventHealth' = lastEventHealth,
  }

  action init = all {
    health' = healthy,
    activeWorkId' = 0,
    handoffInFlight' = 0,
    workFence' = 0,
    actionFence' = 0,
    submittedFence' = 0,
    workPending' = false,
    runningWork' = false,
    backgroundState' = bg_idle,
    writerState' = writer_idle,
    writerEvidence' = false,
    ksGoCalls' = 0,
    previousKsGoCalls' = 0,
    lastEvent' = event_init,
    lastEventHealth' = healthy,
    staleRejected' = false,
    plannerTextRejected' = false,
    handoffRejectCount' = 0,
  }

  action begin_handoff_one = all {
    health == healthy,
    activeWorkId == 0,
    handoffInFlight == 0,
    handoffInFlight' = 1,
    lastEvent' = event_handoff_begin,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    activeWorkId' = activeWorkId,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
    health' = health,
    keep_states,
    keep_evidence,
    keep_call_health,
  }

  action begin_handoff_two = all {
    health == healthy,
    activeWorkId == 0,
    handoffInFlight == 0,
    handoffInFlight' = 2,
    lastEvent' = event_handoff_begin,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    activeWorkId' = activeWorkId,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
    health' = health,
    keep_states,
    keep_evidence,
    keep_call_health,
  }

  action reject_racing_handoff = all {
    handoffInFlight > 0 or activeWorkId > 0,
    handoffRejectCount' = handoffRejectCount + 1,
    staleRejected' = staleRejected,
    plannerTextRejected' = plannerTextRejected,
    lastEvent' = event_reject,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_work,
    keep_states,
    keep_call_health,
  }

  action commit_handoff = all {
    health == healthy,
    activeWorkId == 0,
    handoffInFlight > 0,
    backgroundState != bg_submitted,
    writerState != writer_submitted,
    activeWorkId' = handoffInFlight,
    handoffInFlight' = 0,
    workFence' = workFence + 1,
    actionFence' = actionFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
    staleRejected' = (backgroundState == bg_draft or writerState == writer_planned or writerState == writer_ready),
    plannerTextRejected' = plannerTextRejected,
    handoffRejectCount' = handoffRejectCount,
    backgroundState' = if (backgroundState == bg_draft) bg_rejected else backgroundState,
    writerState' = if (writerState == writer_planned or writerState == writer_ready) writer_rejected else writerState,
    writerEvidence' = writerEvidence,
    lastEvent' = event_handoff_commit,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_call_health,
  }

  action plan_background = all {
    health == healthy,
    backgroundState == bg_idle or backgroundState == bg_done or backgroundState == bg_rejected,
    backgroundState' = bg_draft,
    actionFence' = workFence,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
    writerState' = writerState,
    writerEvidence' = writerEvidence,
    staleRejected' = false,
    plannerTextRejected' = plannerTextRejected,
    handoffRejectCount' = handoffRejectCount,
    lastEvent' = event_plan,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_call_health,
  }

  action plan_writer = all {
    health == healthy,
    writerState == writer_idle or writerState == writer_done or writerState == writer_rejected,
    writerState' = writer_planned,
    writerEvidence' = false,
    backgroundState' = backgroundState,
    actionFence' = workFence,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
    staleRejected' = false,
    plannerTextRejected' = false,
    handoffRejectCount' = handoffRejectCount,
    lastEvent' = event_plan,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_call_health,
  }

  action writer_success = all {
    health == healthy,
    writerState == writer_planned,
    writerState' = writer_ready,
    writerEvidence' = true,
    backgroundState' = backgroundState,
    lastEvent' = event_writer_ready,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_work,
    keep_evidence,
    keep_call_health,
  }

  action reject_planner_text = all {
    writerState == writer_planned,
    not(writerEvidence),
    plannerTextRejected' = true,
    staleRejected' = staleRejected,
    handoffRejectCount' = handoffRejectCount,
    writerState' = writerState,
    writerEvidence' = writerEvidence,
    backgroundState' = backgroundState,
    lastEvent' = event_reject,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_work,
    keep_call_health,
  }

  action enqueue_work = all {
    health == healthy,
    activeWorkId > 0,
    not(workPending),
    not(runningWork),
    workPending' = true,
    runningWork' = runningWork,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = submittedFence,
    staleRejected' = (backgroundState == bg_draft or writerState == writer_planned or writerState == writer_ready),
    plannerTextRejected' = plannerTextRejected,
    handoffRejectCount' = handoffRejectCount,
    backgroundState' = if (backgroundState == bg_draft) bg_rejected else backgroundState,
    writerState' = if (writerState == writer_planned or writerState == writer_ready) writer_rejected else writerState,
    writerEvidence' = writerEvidence,
    lastEvent' = event_plan,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_call_health,
  }

  action submit_work = all {
    health == healthy,
    activeWorkId > 0,
    workPending,
    not(runningWork),
    backgroundState != bg_submitted,
    writerState != writer_submitted,
    runningWork' = true,
    workPending' = false,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = workFence,
    ksGoCalls' = ksGoCalls + 1,
    previousKsGoCalls' = ksGoCalls,
    lastEvent' = event_submit,
    lastEventHealth' = health,
    health' = health,
    keep_states,
    keep_evidence,
  }

  action submit_background = all {
    health == healthy,
    backgroundState == bg_draft,
    actionFence == workFence,
    not(workPending),
    not(runningWork),
    writerState != writer_submitted,
    backgroundState' = bg_submitted,
    writerState' = writerState,
    writerEvidence' = writerEvidence,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = workFence,
    workPending' = workPending,
    runningWork' = runningWork,
    ksGoCalls' = ksGoCalls + 1,
    previousKsGoCalls' = ksGoCalls,
    lastEvent' = event_submit,
    lastEventHealth' = health,
    health' = health,
    keep_evidence,
  }

  action submit_writer = all {
    health == healthy,
    writerState == writer_ready,
    writerEvidence,
    actionFence == workFence,
    not(workPending),
    not(runningWork),
    backgroundState != bg_submitted,
    writerState' = writer_submitted,
    writerEvidence' = writerEvidence,
    backgroundState' = backgroundState,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = workFence,
    workPending' = workPending,
    runningWork' = runningWork,
    ksGoCalls' = ksGoCalls + 1,
    previousKsGoCalls' = ksGoCalls,
    lastEvent' = event_submit,
    lastEventHealth' = health,
    health' = health,
    keep_evidence,
  }

  action complete_work = all {
    runningWork,
    runningWork' = false,
    workPending' = workPending,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    actionFence' = actionFence,
    submittedFence' = submittedFence,
    lastEvent' = event_complete,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_states,
    keep_evidence,
    keep_call_health,
  }

  action complete_background = all {
    backgroundState == bg_submitted,
    backgroundState' = bg_done,
    writerState' = writerState,
    writerEvidence' = writerEvidence,
    lastEvent' = event_complete,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_work,
    keep_evidence,
    keep_call_health,
  }

  action complete_writer = all {
    writerState == writer_submitted,
    writerState' = writer_done,
    writerEvidence' = writerEvidence,
    backgroundState' = backgroundState,
    lastEvent' = event_complete,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_work,
    keep_evidence,
    keep_call_health,
  }

  action reject_submission = all {
    health == terminal or actionFence != workFence or workPending,
    staleRejected' = (actionFence != workFence),
    plannerTextRejected' = plannerTextRejected,
    handoffRejectCount' = handoffRejectCount,
    lastEvent' = event_reject,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_work,
    keep_states,
    keep_call_health,
  }

  action terminal_health = all {
    health == healthy,
    health' = terminal,
    lastEvent' = event_terminal,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    keep_work,
    keep_states,
    keep_evidence,
    keep_call_health,
  }

  action detach_work = all {
    activeWorkId > 0,
    not(workPending),
    not(runningWork),
    backgroundState != bg_submitted,
    writerState != writer_submitted,
    activeWorkId' = 0,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence + 1,
    actionFence' = actionFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
    staleRejected' = (backgroundState == bg_draft or writerState == writer_planned or writerState == writer_ready),
    plannerTextRejected' = plannerTextRejected,
    handoffRejectCount' = handoffRejectCount,
    backgroundState' = if (backgroundState == bg_draft) bg_rejected else backgroundState,
    writerState' = if (writerState == writer_planned or writerState == writer_ready) writer_rejected else writerState,
    writerEvidence' = writerEvidence,
    lastEvent' = event_detach,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_call_health,
  }

  action replan = all {
    health == healthy,
    backgroundState == bg_rejected or writerState == writer_rejected,
    backgroundState != bg_submitted,
    writerState != writer_submitted,
    backgroundState' = if (backgroundState == bg_rejected) bg_idle else backgroundState,
    writerState' = if (writerState == writer_rejected) writer_idle else writerState,
    writerEvidence' = if (writerState == writer_rejected) false else writerEvidence,
    actionFence' = workFence,
    activeWorkId' = activeWorkId,
    handoffInFlight' = handoffInFlight,
    workFence' = workFence,
    submittedFence' = submittedFence,
    workPending' = workPending,
    runningWork' = runningWork,
    staleRejected' = false,
    plannerTextRejected' = false,
    handoffRejectCount' = handoffRejectCount,
    lastEvent' = event_replan,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_call_health,
  }

  action tick = all {
    lastEvent' = lastEvent,
    previousKsGoCalls' = ksGoCalls,
    ksGoCalls' = ksGoCalls,
    health' = health,
    keep_work,
    keep_states,
    keep_evidence,
    keep_call_health,
  }

  action step = any {
    begin_handoff_one,
    begin_handoff_two,
    reject_racing_handoff,
    commit_handoff,
    plan_background,
    plan_writer,
    writer_success,
    reject_planner_text,
    enqueue_work,
    submit_work,
    submit_background,
    submit_writer,
    complete_work,
    complete_background,
    complete_writer,
    reject_submission,
    terminal_health,
    detach_work,
    replan,
    tick,
  }

  val inv_single_work_owner =
    activeWorkId >= 0 and activeWorkId <= 2 and handoffInFlight >= 0 and handoffInFlight <= 2
    and not(activeWorkId > 0 and handoffInFlight > 0)
  val inv_no_simultaneous_execution =
    not(runningWork and backgroundState == bg_submitted)
    and not(runningWork and writerState == writer_submitted)
    and not(backgroundState == bg_submitted and writerState == writer_submitted)
  val inv_submit_was_fresh_and_healthy =
    (lastEvent == event_submit) implies
      (lastEventHealth == healthy and submittedFence == workFence)
  val inv_rejection_has_no_side_effect =
    (lastEvent == event_reject) implies previousKsGoCalls == ksGoCalls
  val inv_writer_has_evidence =
    (writerState == writer_submitted or writerState == writer_done) implies writerEvidence
  val inv_stale_not_submitted =
    not(backgroundState == bg_draft and actionFence != workFence)
    and not((writerState == writer_planned or writerState == writer_ready) and actionFence != workFence)
  val inv_all =
    inv_single_work_owner and inv_no_simultaneous_execution
    and inv_submit_was_fresh_and_healthy and inv_rejection_has_no_side_effect
    and inv_writer_has_evidence and inv_stale_not_submitted

  // Reachability witnesses, not invariants.
  val reach_race_rejected = handoffRejectCount > 0 and handoffInFlight > 0 and activeWorkId == 0 and ksGoCalls == 0
  val reach_race_one_commit = handoffRejectCount > 0 and activeWorkId > 0 and handoffInFlight == 0
  val reach_stale_rejected = staleRejected and actionFence != workFence and previousKsGoCalls == ksGoCalls
  val reach_terminal_rejected = health == terminal and lastEvent == event_reject and previousKsGoCalls == ksGoCalls
  val reach_work_priority_rejected = workPending and lastEvent == event_reject and previousKsGoCalls == ksGoCalls
  val reach_writer_sent = writerState == writer_submitted and writerEvidence and ksGoCalls > 0
  val reach_background_submitted = backgroundState == bg_submitted and actionFence == workFence and ksGoCalls > 0
  val reach_detach_replan = lastEvent == event_replan and actionFence == workFence and previousKsGoCalls == ksGoCalls
  val reach_planner_rejected = plannerTextRejected and previousKsGoCalls == ksGoCalls
  val reach_terminal_after_submission = health == terminal and backgroundState == bg_submitted and lastEvent == event_terminal and ksGoCalls > 0
  val reach_work_after_background = lastEvent == event_submit and runningWork and backgroundState == bg_done
  val reach_detach_after_commit = activeWorkId == 0 and lastEvent == event_detach
}
