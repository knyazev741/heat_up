// LOGIC_SPEC v1.1 C21/I26: bounded three-account cohort independence.
module warmup_cohort {
  type Account = account_a | account_b | account_c

  var behaviorA: int
  var behaviorB: int
  var behaviorC: int
  var windowA: int
  var windowB: int
  var windowC: int
  var goalA: int
  var goalB: int
  var goalC: int
  var changesA: int
  var changesB: int
  var changesC: int
  var lastPlanAccount: Account

  action init = all {
    behaviorA' = 0,
    behaviorB' = 0,
    behaviorC' = 0,
    windowA' = 0,
    windowB' = 0,
    windowC' = 0,
    goalA' = 0,
    goalB' = 0,
    goalC' = 0,
    changesA' = 0,
    changesB' = 0,
    changesC' = 0,
    lastPlanAccount' = account_a,
  }

  action assign_a =
    nondet id = oneOf(Set(1, 2, 3, 4, 5, 6, 7, 8, 9, 10))
    all {
      behaviorA == 0,
      id != behaviorB and id != behaviorC,
      behaviorA' = id,
      behaviorB' = behaviorB,
      behaviorC' = behaviorC,
      windowA' = windowA,
      windowB' = windowB,
      windowC' = windowC,
      goalA' = goalA,
      goalB' = goalB,
      goalC' = goalC,
      changesA' = changesA,
      changesB' = changesB,
      changesC' = changesC,
      lastPlanAccount' = lastPlanAccount,
    }

  action assign_b =
    nondet id = oneOf(Set(1, 2, 3, 4, 5, 6, 7, 8, 9, 10))
    all {
      behaviorB == 0,
      id != behaviorA and id != behaviorC,
      behaviorA' = behaviorA,
      behaviorB' = id,
      behaviorC' = behaviorC,
      windowA' = windowA,
      windowB' = windowB,
      windowC' = windowC,
      goalA' = goalA,
      goalB' = goalB,
      goalC' = goalC,
      changesA' = changesA,
      changesB' = changesB,
      changesC' = changesC,
      lastPlanAccount' = lastPlanAccount,
    }

  action assign_c =
    nondet id = oneOf(Set(1, 2, 3, 4, 5, 6, 7, 8, 9, 10))
    all {
      behaviorC == 0,
      id != behaviorA and id != behaviorB,
      behaviorA' = behaviorA,
      behaviorB' = behaviorB,
      behaviorC' = id,
      windowA' = windowA,
      windowB' = windowB,
      windowC' = windowC,
      goalA' = goalA,
      goalB' = goalB,
      goalC' = goalC,
      changesA' = changesA,
      changesB' = changesB,
      changesC' = changesC,
      lastPlanAccount' = lastPlanAccount,
    }

  action plan_a =
    nondet w = oneOf(Set(1, 2, 3, 4, 5))
    nondet g = oneOf(Set(1, 2, 3, 4))
    all {
      behaviorA > 0,
      windowA' = w,
      goalA' = g,
      changesA' = changesA + 1,
      lastPlanAccount' = account_a,
      behaviorA' = behaviorA,
      behaviorB' = behaviorB,
      behaviorC' = behaviorC,
      windowB' = windowB,
      windowC' = windowC,
      goalB' = goalB,
      goalC' = goalC,
      changesB' = changesB,
      changesC' = changesC,
    }

  action plan_b =
    nondet w = oneOf(Set(1, 2, 3, 4, 5))
    nondet g = oneOf(Set(1, 2, 3, 4))
    all {
      behaviorB > 0,
      windowB' = w,
      goalB' = g,
      changesB' = changesB + 1,
      lastPlanAccount' = account_b,
      behaviorA' = behaviorA,
      behaviorB' = behaviorB,
      behaviorC' = behaviorC,
      windowA' = windowA,
      windowC' = windowC,
      goalA' = goalA,
      goalC' = goalC,
      changesA' = changesA,
      changesC' = changesC,
    }

  action plan_c =
    nondet w = oneOf(Set(1, 2, 3, 4, 5))
    nondet g = oneOf(Set(1, 2, 3, 4))
    all {
      behaviorC > 0,
      windowC' = w,
      goalC' = g,
      changesC' = changesC + 1,
      lastPlanAccount' = account_c,
      behaviorA' = behaviorA,
      behaviorB' = behaviorB,
      behaviorC' = behaviorC,
      windowA' = windowA,
      windowB' = windowB,
      goalA' = goalA,
      goalB' = goalB,
      changesA' = changesA,
      changesB' = changesB,
    }

  action step = any { assign_a, assign_b, assign_c, plan_a, plan_b, plan_c }

  val inv_unique_behaviors =
    ((behaviorA > 0 and behaviorB > 0) implies behaviorA != behaviorB)
    and ((behaviorA > 0 and behaviorC > 0) implies behaviorA != behaviorC)
    and ((behaviorB > 0 and behaviorC > 0) implies behaviorB != behaviorC)
  val inv_behavior_ids_valid = behaviorA >= 0 and behaviorB >= 0 and behaviorC >= 0
  val inv_all = inv_unique_behaviors and inv_behavior_ids_valid

  val reach_three_unique = behaviorA > 0 and behaviorB > 0 and behaviorC > 0 and inv_unique_behaviors
  val reach_independent_plans = changesA > 0 and changesB > 0 and changesC > 0 and lastPlanAccount == account_c
  val reach_natural_window_collision = windowA > 0 and windowA == windowB and windowB == windowC
}
