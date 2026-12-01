// LOGIC_SPEC v1.1 I22–I24 and BEHAVIOR_CATALOG S03: independent AI roles and per-post one-shot.
module warmup_ai_pipeline {
  type Phase = idle | planned | ready_to_send | sent | stale | noop
  type Event = event_init | event_snapshot | event_plan | event_writer | event_sent | event_incoming | event_detach | event_abstain | event_reject | event_stale | event_finish

  var sharedMode: bool
  var phase: Phase
  var plannerProfile: int
  var writerProfile: int
  var requestId: int
  var writerRequestId: int
  var currentPostId: int
  var contextFresh: bool
  var plannerDraft: bool
  var writerDraft: bool
  var completedPostIds: Set[int]
  var sentCount: int
  var sharedSentCount: int
  var lastSentRequestId: int
  var lastSentPlannerProfile: int
  var lastSentWriterProfile: int
  var lastSentPostId: int
  var writerAbstentions: int
  var executedMutationToolCalls: int
  var mutationToolAttempts: int
  var plannerTextAttempts: int
  var writerTargetAttempts: int
  var duplicateSharedAttempts: int
  var incomingEvidenceCount: int
  var threadEpoch: int
  var lastDetachSentCount: int
  var lastEvent: Event

  action keep_models = all {
    plannerProfile' = plannerProfile,
    writerProfile' = writerProfile,
  }

  action keep_evidence = all {
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    writerAbstentions' = writerAbstentions,
    executedMutationToolCalls' = executedMutationToolCalls,
    mutationToolAttempts' = mutationToolAttempts,
    plannerTextAttempts' = plannerTextAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
  }

  action init =
    nondet pp = oneOf(Set(1, 2))
    nondet wp = oneOf(Set(1, 2))
    nondet sm = oneOf(Set(true, false))
    all {
      sharedMode' = sm,
      phase' = idle,
      plannerProfile' = pp,
      writerProfile' = wp,
      requestId' = 0,
      writerRequestId' = 0,
      currentPostId' = 0,
      contextFresh' = false,
      plannerDraft' = false,
      writerDraft' = false,
      completedPostIds' = Set(),
      sentCount' = 0,
      sharedSentCount' = 0,
      lastSentRequestId' = 0,
      lastSentPlannerProfile' = 0,
      lastSentWriterProfile' = 0,
      lastSentPostId' = 0,
      writerAbstentions' = 0,
      executedMutationToolCalls' = 0,
      mutationToolAttempts' = 0,
      plannerTextAttempts' = 0,
      writerTargetAttempts' = 0,
      duplicateSharedAttempts' = 0,
      incomingEvidenceCount' = 0,
      threadEpoch' = 1,
      lastDetachSentCount' = 0,
      lastEvent' = event_init,
    }

  action new_snapshot = all {
    phase == idle,
    contextFresh' = true,
    lastEvent' = event_snapshot,
    sharedMode' = sharedMode,
    phase' = phase,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    plannerDraft' = plannerDraft,
    writerDraft' = writerDraft,
    completedPostIds' = completedPostIds,
    keep_models,
    keep_evidence,
  }

  action plan_public_text =
    nondet post = oneOf(Set(1, 2, 3))
    all {
      phase == idle,
      contextFresh,
      not(sharedMode and completedPostIds.contains(post)),
      phase' = planned,
      requestId' = requestId + 1,
      writerRequestId' = writerRequestId,
      currentPostId' = post,
      contextFresh' = contextFresh,
      plannerDraft' = true,
      writerDraft' = false,
      sharedMode' = sharedMode,
      completedPostIds' = completedPostIds,
      lastEvent' = event_plan,
      keep_models,
      keep_evidence,
    }

  action plan_noop = all {
    phase == idle,
    phase' = noop,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = false,
    writerDraft' = false,
    sharedMode' = sharedMode,
    completedPostIds' = completedPostIds,
    lastEvent' = event_abstain,
    keep_models,
    keep_evidence,
  }

  action writer_success = all {
    phase == planned,
    plannerDraft,
    contextFresh,
    phase' = ready_to_send,
    writerDraft' = true,
    writerRequestId' = requestId,
    lastEvent' = event_writer,
    requestId' = requestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = plannerDraft,
    sharedMode' = sharedMode,
    completedPostIds' = completedPostIds,
    keep_models,
    keep_evidence,
  }

  action writer_abstain = all {
    phase == planned,
    phase' = noop,
    lastEvent' = event_abstain,
    writerAbstentions' = writerAbstentions + 1,
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    executedMutationToolCalls' = executedMutationToolCalls,
    mutationToolAttempts' = mutationToolAttempts,
    plannerTextAttempts' = plannerTextAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = false,
    writerDraft' = false,
    sharedMode' = sharedMode,
    completedPostIds' = completedPostIds,
    keep_models,
  }

  action stale_context = all {
    phase == planned or phase == ready_to_send,
    phase' = stale,
    contextFresh' = false,
    plannerDraft' = false,
    writerDraft' = false,
    lastEvent' = event_stale,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    sharedMode' = sharedMode,
    completedPostIds' = completedPostIds,
    keep_models,
    keep_evidence,
  }

  action replan = all {
    phase == stale or phase == noop,
    phase' = idle,
    contextFresh' = false,
    plannerDraft' = false,
    writerDraft' = false,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    sharedMode' = sharedMode,
    completedPostIds' = completedPostIds,
    lastEvent' = event_snapshot,
    keep_models,
    keep_evidence,
  }

  action send_comment = all {
    phase == ready_to_send,
    contextFresh,
    plannerDraft,
    writerDraft,
    writerRequestId == requestId,
    not(sharedMode and completedPostIds.contains(currentPostId)),
    phase' = sent,
    lastEvent' = event_sent,
    sentCount' = sentCount + 1,
    sharedSentCount' = if (sharedMode) sharedSentCount + 1 else sharedSentCount,
    lastSentRequestId' = requestId,
    lastSentPlannerProfile' = plannerProfile,
    lastSentWriterProfile' = writerProfile,
    lastSentPostId' = currentPostId,
    writerAbstentions' = writerAbstentions,
    executedMutationToolCalls' = executedMutationToolCalls,
    mutationToolAttempts' = mutationToolAttempts,
    plannerTextAttempts' = plannerTextAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = plannerDraft,
    writerDraft' = writerDraft,
    sharedMode' = sharedMode,
    completedPostIds' = if (sharedMode) completedPostIds.union(Set(currentPostId)) else completedPostIds,
    keep_models,
  }

  action finish_episode = all {
    phase == sent,
    phase' = idle,
    contextFresh' = false,
    plannerDraft' = false,
    writerDraft' = false,
    lastEvent' = event_finish,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    sharedMode' = sharedMode,
    completedPostIds' = completedPostIds,
    keep_models,
    keep_evidence,
  }

  action incoming_shared_reply = all {
    sharedMode,
    completedPostIds.contains(currentPostId),
    phase == sent or phase == idle,
    phase' = idle,
    contextFresh' = false,
    plannerDraft' = false,
    writerDraft' = false,
    lastEvent' = event_incoming,
    incomingEvidenceCount' = incomingEvidenceCount + 1,
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    writerAbstentions' = writerAbstentions,
    executedMutationToolCalls' = executedMutationToolCalls,
    mutationToolAttempts' = mutationToolAttempts,
    plannerTextAttempts' = plannerTextAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    sharedMode' = sharedMode,
    completedPostIds' = completedPostIds,
    keep_models,
  }

  action detach_work = all {
    sharedMode,
    phase != ready_to_send,
    sharedMode' = false,
    threadEpoch' = threadEpoch + 1,
    lastDetachSentCount' = sentCount,
    phase' = idle,
    contextFresh' = false,
    plannerDraft' = false,
    writerDraft' = false,
    lastEvent' = event_detach,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    completedPostIds' = completedPostIds,
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    writerAbstentions' = writerAbstentions,
    executedMutationToolCalls' = executedMutationToolCalls,
    mutationToolAttempts' = mutationToolAttempts,
    plannerTextAttempts' = plannerTextAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    keep_models,
  }

  action change_writer_profile =
    nondet wp = oneOf(Set(1, 2, 3))
    all {
      phase == idle or phase == planned,
      writerProfile' = wp,
      plannerProfile' = plannerProfile,
      sharedMode' = sharedMode,
      phase' = phase,
      requestId' = requestId,
      writerRequestId' = writerRequestId,
      currentPostId' = currentPostId,
      contextFresh' = contextFresh,
      plannerDraft' = plannerDraft,
      writerDraft' = writerDraft,
      completedPostIds' = completedPostIds,
      lastEvent' = lastEvent,
      keep_evidence,
    }

  action change_planner_profile =
    nondet pp = oneOf(Set(1, 2, 3))
    all {
      phase == idle,
      plannerProfile' = pp,
      writerProfile' = writerProfile,
      sharedMode' = sharedMode,
      phase' = phase,
      requestId' = requestId,
      writerRequestId' = writerRequestId,
      currentPostId' = currentPostId,
      contextFresh' = contextFresh,
      plannerDraft' = plannerDraft,
      writerDraft' = writerDraft,
      completedPostIds' = completedPostIds,
      lastEvent' = lastEvent,
      keep_evidence,
    }

  action attempt_mutation_tool = all {
    mutationToolAttempts' = mutationToolAttempts + 1,
    executedMutationToolCalls' = executedMutationToolCalls,
    lastEvent' = event_reject,
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    writerAbstentions' = writerAbstentions,
    plannerTextAttempts' = plannerTextAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
    sharedMode' = sharedMode,
    phase' = phase,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = plannerDraft,
    writerDraft' = writerDraft,
    completedPostIds' = completedPostIds,
    keep_models,
  }

  action attempt_planner_text_send = all {
    phase == planned,
    not(writerDraft),
    plannerTextAttempts' = plannerTextAttempts + 1,
    executedMutationToolCalls' = executedMutationToolCalls,
    lastEvent' = event_reject,
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    writerAbstentions' = writerAbstentions,
    mutationToolAttempts' = mutationToolAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
    sharedMode' = sharedMode,
    phase' = phase,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = plannerDraft,
    writerDraft' = writerDraft,
    completedPostIds' = completedPostIds,
    keep_models,
  }

  action attempt_writer_target = all {
    phase == planned,
    writerTargetAttempts' = writerTargetAttempts + 1,
    executedMutationToolCalls' = executedMutationToolCalls,
    lastEvent' = event_reject,
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    writerAbstentions' = writerAbstentions,
    mutationToolAttempts' = mutationToolAttempts,
    plannerTextAttempts' = plannerTextAttempts,
    duplicateSharedAttempts' = duplicateSharedAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
    sharedMode' = sharedMode,
    phase' = phase,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = plannerDraft,
    writerDraft' = writerDraft,
    completedPostIds' = completedPostIds,
    keep_models,
  }

  action attempt_duplicate_shared_post = all {
    sharedMode,
    completedPostIds.contains(currentPostId),
    duplicateSharedAttempts' = duplicateSharedAttempts + 1,
    executedMutationToolCalls' = executedMutationToolCalls,
    lastEvent' = event_reject,
    sentCount' = sentCount,
    sharedSentCount' = sharedSentCount,
    lastSentRequestId' = lastSentRequestId,
    lastSentPlannerProfile' = lastSentPlannerProfile,
    lastSentWriterProfile' = lastSentWriterProfile,
    lastSentPostId' = lastSentPostId,
    writerAbstentions' = writerAbstentions,
    mutationToolAttempts' = mutationToolAttempts,
    plannerTextAttempts' = plannerTextAttempts,
    writerTargetAttempts' = writerTargetAttempts,
    incomingEvidenceCount' = incomingEvidenceCount,
    threadEpoch' = threadEpoch,
    lastDetachSentCount' = lastDetachSentCount,
    sharedMode' = sharedMode,
    phase' = phase,
    requestId' = requestId,
    writerRequestId' = writerRequestId,
    currentPostId' = currentPostId,
    contextFresh' = contextFresh,
    plannerDraft' = plannerDraft,
    writerDraft' = writerDraft,
    completedPostIds' = completedPostIds,
    keep_models,
  }

  action step = any {
    new_snapshot,
    plan_public_text,
    plan_noop,
    writer_success,
    writer_abstain,
    stale_context,
    replan,
    send_comment,
    finish_episode,
    incoming_shared_reply,
    detach_work,
    change_writer_profile,
    change_planner_profile,
    attempt_mutation_tool,
    attempt_planner_text_send,
    attempt_writer_target,
    attempt_duplicate_shared_post,
  }

  val inv_models_valid = plannerProfile > 0 and writerProfile > 0
  val inv_no_mutation_tools = executedMutationToolCalls == 0
  val inv_writer_request_matches =
    (phase == ready_to_send) implies (writerDraft and writerRequestId == requestId and contextFresh)
  val inv_send_has_writer_evidence =
    (sentCount > 0) implies
      (lastSentRequestId > 0 and lastSentPlannerProfile > 0 and lastSentWriterProfile > 0 and lastSentPostId > 0)
  val inv_at_most_one_send_per_request = sentCount <= requestId
  val inv_shared_post_ids_unique = completedPostIds.size() == sharedSentCount
  val inv_shared_completed_not_ready =
    (sharedMode and completedPostIds.contains(currentPostId)) implies
      (phase != ready_to_send and phase != planned)
  val inv_all =
    inv_models_valid and inv_no_mutation_tools and inv_writer_request_matches
    and inv_send_has_writer_evidence and inv_at_most_one_send_per_request
    and inv_shared_post_ids_unique and inv_shared_completed_not_ready

  // Reachability witnesses, not invariants.
  val reach_same_model_distinct_roles =
    lastEvent == event_sent and sentCount > 0 and lastSentPlannerProfile == lastSentWriterProfile
  val reach_shared_comment = sharedMode and completedPostIds.contains(lastSentPostId) and lastSentPostId > 0
  val reach_new_post_after_one_shot = sharedMode and completedPostIds.size() >= 2
  val reach_writer_abstain = lastEvent == event_abstain and writerAbstentions > 0 and lastSentRequestId < requestId
  val reach_stale_context = phase == stale and lastSentRequestId < requestId
  val reach_detach = threadEpoch > 1 and not(sharedMode)
  val reach_detach_after_comment = lastDetachSentCount > 0 and lastDetachSentCount == sentCount and threadEpoch > 1 and not(sharedMode)
  val reach_mutation_tool_rejected = lastEvent == event_reject and mutationToolAttempts > 0 and executedMutationToolCalls == 0
  val reach_planner_text_rejected = lastEvent == event_reject and plannerTextAttempts > 0 and lastSentRequestId < requestId
  val reach_writer_target_rejected = lastEvent == event_reject and writerTargetAttempts > 0 and lastSentRequestId < requestId
  val reach_duplicate_shared_rejected = lastEvent == event_reject and duplicateSharedAttempts > 0 and completedPostIds.size() == sharedSentCount
  val reach_incoming_evidence = lastEvent == event_incoming and incomingEvidenceCount > 0 and phase == idle
}
