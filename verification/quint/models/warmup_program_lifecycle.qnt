// LOGIC_SPEC v1.1 §5–6: continuous Program, typed readiness and WorkAssignment.
module warmup_program_lifecycle {
  type ProgramState = baseline | warming | ready | attaching | attached | incident_hold | closed
  type PreviousState = prev_warming | prev_ready | prev_attached
  type WorkMode = no_work | exclusive | passive_shared
  type WorkType = no_work_type | order | future_work
  type Decision = no_decision | eligible | expired
  type Health = healthy | degraded
  type CloseCause = no_close | terminal | deleted | admin

  var program: ProgramState
  var stateBeforeAttach: PreviousState
  var stateBeforeIncident: PreviousState
  var workMode: WorkMode
  var workType: WorkType
  var lastWorkType: WorkType
  var workPaused: bool
  var futureSharedAllowed: bool
  var behaviorId: int
  var originalBehaviorId: int
  var decision: Decision
  var decisionId: int
  var decisionProgramRevision: int
  var decisionEvidenceRevision: int
  var programRevision: int
  var evidenceRevision: int
  var workRevision: int
  var workFence: int
  var health: Health
  var manualHold: bool
  var incompatibleOpen: bool
  var unknownOpen: bool
  var evidenceFresh: bool
  var closeCause: CloseCause
  var detachCount: int
  var attachRejected: int

  val decision_matches =
    decision == eligible and decisionId > 0
    and decisionProgramRevision == programRevision
    and decisionEvidenceRevision == evidenceRevision

  val readiness_ok =
    decision_matches and health == healthy and not(manualHold)
    and evidenceFresh and not(unknownOpen) and closeCause == no_close

  action keep_identity = all {
    behaviorId' = behaviorId,
    originalBehaviorId' = originalBehaviorId,
    futureSharedAllowed' = futureSharedAllowed,
  }

  action keep_work = all {
    stateBeforeAttach' = stateBeforeAttach,
    stateBeforeIncident' = stateBeforeIncident,
    workMode' = workMode,
    workType' = workType,
    lastWorkType' = lastWorkType,
    workPaused' = workPaused,
  }

  action keep_decision = all {
    decision' = decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
  }

  action keep_revisions = all {
    programRevision' = programRevision,
    evidenceRevision' = evidenceRevision,
    workRevision' = workRevision,
    workFence' = workFence,
  }

  action keep_health = all {
    health' = health,
    manualHold' = manualHold,
  }

  action keep_evidence = all {
    incompatibleOpen' = incompatibleOpen,
    unknownOpen' = unknownOpen,
    evidenceFresh' = evidenceFresh,
  }

  action keep_close = all {
    closeCause' = closeCause,
    detachCount' = detachCount,
  }

  action keep_reject = all {
    attachRejected' = attachRejected,
  }

  action init =
    nondet id = oneOf(Set(1, 2, 3, 4))
    nondet fs = oneOf(Set(true, false))
    all {
      program' = warming,
      stateBeforeAttach' = prev_warming,
      stateBeforeIncident' = prev_warming,
      workMode' = no_work,
      workType' = no_work_type,
      lastWorkType' = no_work_type,
      workPaused' = false,
      futureSharedAllowed' = fs,
      behaviorId' = id,
      originalBehaviorId' = id,
      decision' = no_decision,
      decisionId' = 0,
      decisionProgramRevision' = 0,
      decisionEvidenceRevision' = 0,
      programRevision' = 1,
      evidenceRevision' = 1,
      workRevision' = 0,
      workFence' = 0,
      health' = healthy,
      manualHold' = false,
      incompatibleOpen' = false,
      unknownOpen' = false,
      evidenceFresh' = true,
      closeCause' = no_close,
      detachCount' = 0,
      attachRejected' = 0,
    }

  action evaluate_readiness = all {
    program != closed,
    health == healthy,
    not(manualHold),
    evidenceFresh,
    not(unknownOpen),
    closeCause == no_close,
    decision' = eligible,
    decisionId' = decisionId + 1,
    decisionProgramRevision' = programRevision,
    decisionEvidenceRevision' = evidenceRevision,
    program' = program,
    keep_identity,
    keep_work,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action expire_decision = all {
    program' = if (program == ready) warming else program,
    decision' = expired,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    keep_identity,
    keep_work,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action bump_program_revision = all {
    program != closed,
    program' = if (program == ready) warming else program,
    programRevision' = programRevision + 1,
    evidenceRevision' = evidenceRevision,
    workRevision' = workRevision,
    workFence' = workFence,
    decision' = decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    keep_identity,
    keep_work,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action bump_evidence_revision = all {
    program != closed,
    program' = if (program == ready) warming else program,
    evidenceRevision' = evidenceRevision + 1,
    programRevision' = programRevision,
    workRevision' = workRevision,
    workFence' = workFence,
    decision' = decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    keep_identity,
    keep_work,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action degrade_health = all {
    program != closed,
    program' = if (program == ready) warming else program,
    decision' = if (program == ready) expired else decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    health' = degraded,
    manualHold' = manualHold,
    keep_identity,
    keep_work,
    keep_revisions,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action restore_health = all {
    health' = healthy,
    manualHold' = manualHold,
    program' = program,
    keep_identity,
    keep_work,
    keep_decision,
    keep_revisions,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action become_ready = all {
    program == warming,
    readiness_ok,
    program' = ready,
    keep_identity,
    keep_work,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action begin_attach_exclusive =
    nondet wt = oneOf(Set(order, future_work))
    all {
      (program == warming or program == ready),
      readiness_ok,
      program' = attaching,
      stateBeforeAttach' = if (program == warming) prev_warming else prev_ready,
      workMode' = exclusive,
      workType' = wt,
      stateBeforeIncident' = stateBeforeIncident,
      lastWorkType' = lastWorkType,
      workPaused' = false,
      workRevision' = workRevision + 1,
      workFence' = workFence + 1,
      programRevision' = programRevision,
      evidenceRevision' = evidenceRevision,
      keep_identity,
      keep_decision,
      keep_health,
      keep_evidence,
      keep_close,
      keep_reject,
    }

  action begin_attach_shared_order = all {
    (program == warming or program == ready),
    readiness_ok,
    program' = attaching,
    stateBeforeAttach' = if (program == warming) prev_warming else prev_ready,
    workMode' = passive_shared,
    workType' = order,
    stateBeforeIncident' = stateBeforeIncident,
    lastWorkType' = lastWorkType,
    workPaused' = false,
    workRevision' = workRevision + 1,
    workFence' = workFence + 1,
    programRevision' = programRevision,
    evidenceRevision' = evidenceRevision,
    keep_identity,
    keep_decision,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action begin_attach_shared_future = all {
    (program == warming or program == ready),
    readiness_ok,
    futureSharedAllowed,
    program' = attaching,
    stateBeforeAttach' = if (program == warming) prev_warming else prev_ready,
    workMode' = passive_shared,
    workType' = future_work,
    stateBeforeIncident' = stateBeforeIncident,
    lastWorkType' = lastWorkType,
    workPaused' = false,
    workRevision' = workRevision + 1,
    workFence' = workFence + 1,
    programRevision' = programRevision,
    evidenceRevision' = evidenceRevision,
    keep_identity,
    keep_decision,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action reject_attach = all {
    (program == warming or program == ready),
    not(readiness_ok),
    attachRejected' = attachRejected + 1,
    program' = program,
    keep_identity,
    keep_work,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
  }

  action complete_attach = all {
    program == attaching,
    readiness_ok,
    not(incompatibleOpen),
    program' = attached,
    lastWorkType' = workType,
    stateBeforeAttach' = stateBeforeAttach,
    stateBeforeIncident' = stateBeforeIncident,
    workMode' = workMode,
    workType' = workType,
    workPaused' = false,
    decision' = no_decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    keep_identity,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action abort_attach = all {
    program == attaching,
    not(incompatibleOpen),
    not(unknownOpen),
    program' = if (stateBeforeAttach == prev_ready and readiness_ok) ready else warming,
    workMode' = no_work,
    workType' = no_work_type,
    stateBeforeAttach' = stateBeforeAttach,
    stateBeforeIncident' = stateBeforeIncident,
    lastWorkType' = lastWorkType,
    workPaused' = false,
    workFence' = workFence + 1,
    workRevision' = workRevision + 1,
    programRevision' = programRevision,
    evidenceRevision' = evidenceRevision,
    decision' = if (stateBeforeAttach == prev_ready and readiness_ok) decision else no_decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    keep_identity,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action open_incompatible = all {
    program == attaching,
    incompatibleOpen' = true,
    unknownOpen' = unknownOpen,
    evidenceFresh' = evidenceFresh,
    program' = program,
    keep_identity,
    keep_work,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_close,
    keep_reject,
  }

  action resolve_incompatible = all {
    incompatibleOpen,
    incompatibleOpen' = false,
    unknownOpen' = unknownOpen,
    evidenceFresh' = evidenceFresh,
    program' = program,
    keep_identity,
    keep_work,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_close,
    keep_reject,
  }

  action mark_unknown = all {
    program != closed,
    program' = if (program == ready) warming else program,
    decision' = if (program == ready) expired else decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    unknownOpen' = true,
    incompatibleOpen' = incompatibleOpen,
    evidenceFresh' = evidenceFresh,
    keep_identity,
    keep_work,
    keep_revisions,
    keep_health,
    keep_close,
    keep_reject,
  }

  action reconcile_unknown = all {
    unknownOpen,
    unknownOpen' = false,
    incompatibleOpen' = incompatibleOpen,
    evidenceFresh' = true,
    program' = program,
    keep_identity,
    keep_work,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_close,
    keep_reject,
  }

  action detach_work = all {
    program == attached,
    not(unknownOpen),
    health == healthy,
    closeCause == no_close,
    program' = warming,
    workMode' = no_work,
    workType' = no_work_type,
    stateBeforeAttach' = stateBeforeAttach,
    stateBeforeIncident' = stateBeforeIncident,
    lastWorkType' = lastWorkType,
    workPaused' = false,
    workFence' = workFence + 1,
    workRevision' = workRevision + 1,
    programRevision' = programRevision,
    evidenceRevision' = evidenceRevision,
    decision' = no_decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    closeCause' = closeCause,
    detachCount' = detachCount + 1,
    attachRejected' = attachRejected,
    keep_identity,
    keep_health,
    keep_evidence,
  }

  action pause_order = all {
    program == attached,
    workType == order,
    workPaused' = true,
    program' = program,
    stateBeforeAttach' = stateBeforeAttach,
    stateBeforeIncident' = stateBeforeIncident,
    workMode' = workMode,
    workType' = workType,
    lastWorkType' = lastWorkType,
    keep_identity,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action resume_order = all {
    program == attached,
    workType == order,
    workPaused' = false,
    program' = program,
    stateBeforeAttach' = stateBeforeAttach,
    stateBeforeIncident' = stateBeforeIncident,
    workMode' = workMode,
    workType' = workType,
    lastWorkType' = lastWorkType,
    keep_identity,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action enter_incident_hold = all {
    program == warming or program == ready or program == attached,
    stateBeforeIncident' = if (program == attached) prev_attached else if (program == ready) prev_ready else prev_warming,
    program' = incident_hold,
    health' = degraded,
    manualHold' = manualHold,
    stateBeforeAttach' = stateBeforeAttach,
    workMode' = workMode,
    workType' = workType,
    lastWorkType' = lastWorkType,
    workPaused' = workPaused,
    keep_identity,
    keep_decision,
    keep_revisions,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action recover_to_baseline = all {
    program == incident_hold,
    health == healthy,
    evidenceFresh,
    not(unknownOpen),
    closeCause == no_close,
    program' = baseline,
    decision' = no_decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    keep_identity,
    keep_work,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action finish_incident_detach = all {
    program == baseline,
    stateBeforeIncident == prev_attached,
    workMode != no_work,
    health == healthy,
    not(unknownOpen),
    program' = warming,
    stateBeforeIncident' = prev_warming,
    stateBeforeAttach' = stateBeforeAttach,
    workMode' = no_work,
    workType' = no_work_type,
    lastWorkType' = lastWorkType,
    workPaused' = false,
    workFence' = workFence + 1,
    workRevision' = workRevision + 1,
    programRevision' = programRevision,
    evidenceRevision' = evidenceRevision,
    decision' = no_decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    closeCause' = closeCause,
    detachCount' = detachCount + 1,
    attachRejected' = attachRejected,
    keep_identity,
    keep_health,
    keep_evidence,
  }

  action finish_incident_without_work = all {
    program == baseline,
    stateBeforeIncident != prev_attached,
    health == healthy,
    not(unknownOpen),
    program' = warming,
    stateBeforeIncident' = prev_warming,
    stateBeforeAttach' = stateBeforeAttach,
    workMode' = no_work,
    workType' = no_work_type,
    lastWorkType' = lastWorkType,
    workPaused' = false,
    keep_identity,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action close_admin = all {
    program != closed,
    program' = closed,
    closeCause' = admin,
    detachCount' = detachCount,
    workMode' = no_work,
    workType' = no_work_type,
    stateBeforeAttach' = stateBeforeAttach,
    stateBeforeIncident' = stateBeforeIncident,
    lastWorkType' = lastWorkType,
    workPaused' = false,
    decision' = no_decision,
    decisionId' = decisionId,
    decisionProgramRevision' = decisionProgramRevision,
    decisionEvidenceRevision' = decisionEvidenceRevision,
    keep_identity,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_reject,
  }

  action terminate_account =
    nondet cause = oneOf(Set(terminal, deleted))
    all {
      program != closed,
      program' = closed,
      closeCause' = cause,
      detachCount' = detachCount,
      workMode' = no_work,
      workType' = no_work_type,
      stateBeforeAttach' = stateBeforeAttach,
      stateBeforeIncident' = stateBeforeIncident,
      lastWorkType' = lastWorkType,
      workPaused' = false,
      decision' = no_decision,
      decisionId' = decisionId,
      decisionProgramRevision' = decisionProgramRevision,
      decisionEvidenceRevision' = decisionEvidenceRevision,
      keep_identity,
      keep_revisions,
      keep_health,
      keep_evidence,
      keep_reject,
    }

  action tick = all {
    program' = program,
    keep_identity,
    keep_work,
    keep_decision,
    keep_revisions,
    keep_health,
    keep_evidence,
    keep_close,
    keep_reject,
  }

  action step = any {
    evaluate_readiness,
    expire_decision,
    bump_program_revision,
    bump_evidence_revision,
    degrade_health,
    restore_health,
    become_ready,
    begin_attach_exclusive,
    begin_attach_shared_order,
    begin_attach_shared_future,
    reject_attach,
    complete_attach,
    abort_attach,
    open_incompatible,
    resolve_incompatible,
    mark_unknown,
    reconcile_unknown,
    detach_work,
    pause_order,
    resume_order,
    enter_incident_hold,
    recover_to_baseline,
    finish_incident_detach,
    finish_incident_without_work,
    close_admin,
    terminate_account,
    tick,
  }

  val inv_closed_has_cause = (program == closed) == (closeCause != no_close)
  val inv_ready_requires_decision = (program == ready) implies readiness_ok
  val inv_attached_has_work =
    (program == attached) implies
      (workMode != no_work and workType != no_work_type and closeCause == no_close)
  val inv_free_has_no_work = (workMode == no_work) == (workType == no_work_type)
  val inv_attached_no_incompatible = (program == attached) implies not(incompatibleOpen)
  val inv_behavior_identity_stable = behaviorId == originalBehaviorId
  val inv_behavior_id_valid = behaviorId > 0
  val inv_shared_capability =
    (workMode == passive_shared) implies (workType == order or futureSharedAllowed)
  val inv_pause_keeps_order = workPaused implies (workType == order and workMode != no_work)
  val inv_all =
    inv_closed_has_cause and inv_ready_requires_decision and inv_attached_has_work
    and inv_free_has_no_work and inv_attached_no_incompatible
    and inv_behavior_identity_stable and inv_behavior_id_valid
    and inv_shared_capability and inv_pause_keeps_order

  // Reachability witnesses, not invariants.
  val reach_order_detach = detachCount > 0 and program == warming and lastWorkType == order
  val reach_shared_order = program == attached and workMode == passive_shared and workType == order
  val reach_future_exclusive = program == attached and workMode == exclusive and workType == future_work
  val reach_future_shared = program == attached and workMode == passive_shared and workType == future_work and futureSharedAllowed
  val reach_pause_shared = workPaused and workMode == passive_shared and program == attached
  val reach_pause_exclusive = workPaused and workMode == exclusive and program == attached
  val reach_attach_rejected_stale = attachRejected > 0 and decisionProgramRevision != programRevision and program != attached
  val reach_recovery_baseline = program == baseline and stateBeforeIncident == prev_attached and decision == no_decision and workMode != no_work
}
