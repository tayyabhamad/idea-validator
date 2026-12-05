import type { Verdict } from '../api/types.ts';

// Real outputs of the Verdict Engine (services/verdict, rules in config/verdict.yaml),
// captured once so the mock data has exactly the shape and wording the engine produces.
/** Portfolio weights, the worked example in the project description: 70.5, GO, borderline. */
export const borderlineGo: Verdict = {
  "idea_id": "idea-1",
  "version": 1,
  "run_id": "run-validate-1",
  "verdict": "GO",
  "stability": "BORDERLINE",
  "score": 70.5,
  "confidence": 0.79,
  "gates": {
    "evidence": "pass",
    "feasibility": "pass",
    "risk": "pass",
    "duplicate": "pass"
  },
  "gate_details": {},
  "weights": {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20
  },
  "thresholds": {
    "T_go": 70,
    "T_no": 50,
    "floor": 1.5
  },
  "scores": [
    {
      "dimension": "demand_pain",
      "score": 3.5,
      "confidence": 0.8,
      "evidence_ids": [
        "hn-4411#c0",
        "gh-9021#c2",
        "yc-310#c1"
      ],
      "features": {
        "complaint_count": 14,
        "n_sources": 5,
        "n_platforms": 3,
        "recency_months": 4
      },
      "reason": "Fourteen complaints across three platforms describe the same pain in the last four months.",
      "rubric_version": "demand_pain@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "competition",
      "score": 2,
      "confidence": 0.7,
      "evidence_ids": [
        "yc-310#c0",
        "ph-778#c1"
      ],
      "features": {
        "direct_competitors": 6,
        "funded_competitors": 2
      },
      "reason": "Six direct competitors exist and two of them are funded.",
      "rubric_version": "competition@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "differentiation",
      "score": 3,
      "confidence": 0.65,
      "evidence_ids": [
        "ph-778#c3",
        "gh-9021#c0"
      ],
      "features": {
        "gap_overlap": 0.42,
        "nearest_similarity": 0.71
      },
      "reason": "The idea covers a gap that two of the six competitors leave open.",
      "rubric_version": "differentiation@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "feasibility",
      "score": 4,
      "confidence": 0.75,
      "evidence_ids": [
        "gh-1200#c1"
      ],
      "features": {
        "effort_hours": 190,
        "hours_available": 240,
        "skills_matched": 3,
        "skills_missing": [
          "vector search"
        ]
      },
      "reason": "About 190 hours of work against 240 hours available, with one missing skill.",
      "rubric_version": "feasibility@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "risk",
      "score": 3.5,
      "confidence": 0.6,
      "evidence_ids": [
        "hn-5120#c0"
      ],
      "features": {
        "private_data": false,
        "platform_dependency": "one public API"
      },
      "reason": "No private data is needed, but the product depends on one public API.",
      "rubric_version": "risk@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "learning",
      "score": 4.5,
      "confidence": 0.7,
      "evidence_ids": [
        "gh-1200#c0"
      ],
      "features": {
        "new_skills": [
          "vector search",
          "evaluation"
        ],
        "portfolio_fit": 0.8
      },
      "reason": "The build adds two skills the profile lists as wanted.",
      "rubric_version": "learning@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    }
  ],
  "weakest_dimension": "competition",
  "what_would_make_go": [
    {
      "change": "Raise feasibility from 4 to 4.5: cut scope to the core feature, or add hours or a teammate",
      "kind": "score",
      "dimension": "feasibility",
      "from_score": 4,
      "to_score": 4.5,
      "new_score": 73,
      "new_verdict": "GO",
      "new_stability": "STABLE"
    },
    {
      "change": "Raise learning from 4.5 to 5: pick a stack that includes a skill you want to learn",
      "kind": "score",
      "dimension": "learning",
      "from_score": 4.5,
      "to_score": 5,
      "new_score": 72.5,
      "new_verdict": "GO",
      "new_stability": "STABLE"
    },
    {
      "change": "Raise demand_pain from 3.5 to 4: target a user group whose complaints appear in more sources",
      "kind": "score",
      "dimension": "demand_pain",
      "from_score": 3.5,
      "to_score": 4,
      "new_score": 72,
      "new_verdict": "GO",
      "new_stability": "STABLE"
    }
  ],
  "sensitivity": {
    "runs": 14,
    "flipped": 4,
    "flips": [
      {
        "change": "competition weight +20%",
        "score": 69.42,
        "verdict": "PIVOT"
      },
      {
        "change": "feasibility weight -20%",
        "score": 69.87,
        "verdict": "PIVOT"
      },
      {
        "change": "learning weight -20%",
        "score": 69.53,
        "verdict": "PIVOT"
      },
      {
        "change": "risk score -1",
        "score": 68.5,
        "verdict": "PIVOT"
      }
    ]
  },
  "versions": {
    "engine": "m11@v1",
    "rubrics": "r1",
    "profile_weights": "w1"
  },
  "reasons": [
    "All four gates passed.",
    "Weighted score 70.5 of 100 using the portfolio weights.",
    "Score is at or above the GO line (70) and no score is below the floor (1.5).",
    "Borderline: 4 of 14 sensitivity runs change the verdict, for example competition weight +20% gives PIVOT at 69.42."
  ],
  "missing": []
};

/** Version 2 of the same idea after the what-if "competition 2 to 3": 73.5, stable GO. */
export const stableGoV2: Verdict = {
  "idea_id": "idea-1",
  "version": 2,
  "run_id": "run-whatif-1",
  "verdict": "GO",
  "stability": "STABLE",
  "score": 73.5,
  "confidence": 0.79,
  "gates": {
    "evidence": "pass",
    "feasibility": "pass",
    "risk": "pass",
    "duplicate": "pass"
  },
  "gate_details": {},
  "weights": {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20
  },
  "thresholds": {
    "T_go": 70,
    "T_no": 50,
    "floor": 1.5
  },
  "scores": [
    {
      "dimension": "demand_pain",
      "score": 3.5,
      "confidence": 0.8,
      "evidence_ids": [
        "hn-4411#c0",
        "gh-9021#c2",
        "yc-310#c1"
      ],
      "features": {
        "complaint_count": 14,
        "n_sources": 5,
        "n_platforms": 3,
        "recency_months": 4
      },
      "reason": "Fourteen complaints across three platforms describe the same pain in the last four months.",
      "rubric_version": "demand_pain@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "competition",
      "score": 3,
      "confidence": 0.7,
      "evidence_ids": [
        "yc-310#c0",
        "ph-778#c1"
      ],
      "features": {
        "direct_competitors": 6,
        "funded_competitors": 2
      },
      "reason": "Six direct competitors exist and two of them are funded.",
      "rubric_version": "competition@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "differentiation",
      "score": 3,
      "confidence": 0.65,
      "evidence_ids": [
        "ph-778#c3",
        "gh-9021#c0"
      ],
      "features": {
        "gap_overlap": 0.42,
        "nearest_similarity": 0.71
      },
      "reason": "The idea covers a gap that two of the six competitors leave open.",
      "rubric_version": "differentiation@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "feasibility",
      "score": 4,
      "confidence": 0.75,
      "evidence_ids": [
        "gh-1200#c1"
      ],
      "features": {
        "effort_hours": 190,
        "hours_available": 240,
        "skills_matched": 3,
        "skills_missing": [
          "vector search"
        ]
      },
      "reason": "About 190 hours of work against 240 hours available, with one missing skill.",
      "rubric_version": "feasibility@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "risk",
      "score": 3.5,
      "confidence": 0.6,
      "evidence_ids": [
        "hn-5120#c0"
      ],
      "features": {
        "private_data": false,
        "platform_dependency": "one public API"
      },
      "reason": "No private data is needed, but the product depends on one public API.",
      "rubric_version": "risk@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "learning",
      "score": 4.5,
      "confidence": 0.7,
      "evidence_ids": [
        "gh-1200#c0"
      ],
      "features": {
        "new_skills": [
          "vector search",
          "evaluation"
        ],
        "portfolio_fit": 0.8
      },
      "reason": "The build adds two skills the profile lists as wanted.",
      "rubric_version": "learning@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    }
  ],
  "weakest_dimension": "competition",
  "what_would_make_go": [],
  "sensitivity": {
    "runs": 14,
    "flipped": 0,
    "flips": []
  },
  "versions": {
    "engine": "m11@v1",
    "rubrics": "r1",
    "profile_weights": "w1"
  },
  "reasons": [
    "All four gates passed.",
    "Weighted score 73.5 of 100 using the portfolio weights.",
    "Score is at or above the GO line (70) and no score is below the floor (1.5).",
    "Stable: none of the 14 sensitivity runs changes the verdict."
  ],
  "missing": []
};

/** The same idea after one accepted objection on demand and pain: PIVOT. */
export const challenged: Verdict = {
  "idea_id": "idea-1",
  "version": 1,
  "run_id": "run-challenge-1",
  "verdict": "PIVOT",
  "stability": "BORDERLINE",
  "score": 69,
  "confidence": 0.778,
  "gates": {
    "evidence": "pass",
    "feasibility": "pass",
    "risk": "pass",
    "duplicate": "pass"
  },
  "gate_details": {},
  "weights": {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20
  },
  "thresholds": {
    "T_go": 70,
    "T_no": 50,
    "floor": 1.5
  },
  "scores": [
    {
      "dimension": "demand_pain",
      "score": 3,
      "confidence": 0.7,
      "evidence_ids": [
        "hn-4411#c0",
        "gh-9021#c2",
        "yc-310#c1"
      ],
      "features": {
        "complaint_count": 14,
        "n_sources": 5,
        "n_platforms": 3,
        "recency_months": 4
      },
      "reason": "Fourteen complaints across three platforms describe the same pain in the last four months.",
      "rubric_version": "demand_pain@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "competition",
      "score": 2,
      "confidence": 0.7,
      "evidence_ids": [
        "yc-310#c0",
        "ph-778#c1"
      ],
      "features": {
        "direct_competitors": 6,
        "funded_competitors": 2
      },
      "reason": "Six direct competitors exist and two of them are funded.",
      "rubric_version": "competition@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "differentiation",
      "score": 3,
      "confidence": 0.65,
      "evidence_ids": [
        "ph-778#c3",
        "gh-9021#c0"
      ],
      "features": {
        "gap_overlap": 0.42,
        "nearest_similarity": 0.71
      },
      "reason": "The idea covers a gap that two of the six competitors leave open.",
      "rubric_version": "differentiation@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "feasibility",
      "score": 4,
      "confidence": 0.75,
      "evidence_ids": [
        "gh-1200#c1"
      ],
      "features": {
        "effort_hours": 190,
        "hours_available": 240,
        "skills_matched": 3,
        "skills_missing": [
          "vector search"
        ]
      },
      "reason": "About 190 hours of work against 240 hours available, with one missing skill.",
      "rubric_version": "feasibility@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "risk",
      "score": 3.5,
      "confidence": 0.6,
      "evidence_ids": [
        "hn-5120#c0"
      ],
      "features": {
        "private_data": false,
        "platform_dependency": "one public API"
      },
      "reason": "No private data is needed, but the product depends on one public API.",
      "rubric_version": "risk@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "learning",
      "score": 4.5,
      "confidence": 0.7,
      "evidence_ids": [
        "gh-1200#c0"
      ],
      "features": {
        "new_skills": [
          "vector search",
          "evaluation"
        ],
        "portfolio_fit": 0.8
      },
      "reason": "The build adds two skills the profile lists as wanted.",
      "rubric_version": "learning@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    }
  ],
  "weakest_dimension": "competition",
  "what_would_make_go": [
    {
      "change": "Raise feasibility from 4 to 5: cut scope to the core feature, or add hours or a teammate",
      "kind": "score",
      "dimension": "feasibility",
      "from_score": 4,
      "to_score": 5,
      "new_score": 74,
      "new_verdict": "GO",
      "new_stability": "STABLE"
    },
    {
      "change": "Raise demand_pain from 3 to 4: target a user group whose complaints appear in more sources",
      "kind": "score",
      "dimension": "demand_pain",
      "from_score": 3,
      "to_score": 4,
      "new_score": 72,
      "new_verdict": "GO",
      "new_stability": "STABLE"
    },
    {
      "change": "Raise competition from 2 to 3: narrow to a less crowded segment",
      "kind": "score",
      "dimension": "competition",
      "from_score": 2,
      "to_score": 3,
      "new_score": 72,
      "new_verdict": "GO",
      "new_stability": "STABLE"
    }
  ],
  "sensitivity": {
    "runs": 14,
    "flipped": 3,
    "flips": [
      {
        "change": "competition weight -20%",
        "score": 70.02,
        "verdict": "GO"
      },
      {
        "change": "learning weight +20%",
        "score": 70.05,
        "verdict": "GO"
      },
      {
        "change": "risk score +1",
        "score": 71,
        "verdict": "GO"
      }
    ]
  },
  "versions": {
    "engine": "m11@v1",
    "rubrics": "r1",
    "profile_weights": "w1"
  },
  "reasons": [
    "All four gates passed.",
    "Weighted score 69 of 100 using the portfolio weights.",
    "Score is between the NO-GO line (50) and the GO line (70). Weakest dimension: competition.",
    "Borderline: 3 of 14 sensitivity runs change the verdict, for example competition weight -20% gives GO at 70.02."
  ],
  "missing": []
};

/** Evidence gate failed: too few sources and two dimensions without a score. */
export const insufficient: Verdict = {
  "idea_id": "idea-2",
  "version": 1,
  "run_id": "run-validate-2",
  "verdict": "INSUFFICIENT_EVIDENCE",
  "stability": "STABLE",
  "score": null,
  "confidence": null,
  "gates": {
    "evidence": "fail",
    "feasibility": "not_checked",
    "risk": "not_checked",
    "duplicate": "not_checked"
  },
  "gate_details": {
    "evidence": "2 independent source(s) found, 3 needed; 1 platform(s) found, 2 needed; no evidence-backed score for: competition, differentiation"
  },
  "weights": {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20
  },
  "thresholds": {
    "T_go": 70,
    "T_no": 50,
    "floor": 1.5
  },
  "scores": [
    {
      "dimension": "demand_pain",
      "score": 3.5,
      "confidence": 0.8,
      "evidence_ids": [
        "hn-4411#c0",
        "gh-9021#c2",
        "yc-310#c1"
      ],
      "features": {
        "complaint_count": 14,
        "n_sources": 5,
        "n_platforms": 3,
        "recency_months": 4
      },
      "reason": "Fourteen complaints across three platforms describe the same pain in the last four months.",
      "rubric_version": "demand_pain@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "competition",
      "score": null,
      "confidence": 0,
      "evidence_ids": [],
      "features": {},
      "reason": "No evidence the scorer could cite.",
      "rubric_version": "competition@v1",
      "model": "scorer-ft-v1",
      "abstained": true
    },
    {
      "dimension": "differentiation",
      "score": null,
      "confidence": 0,
      "evidence_ids": [],
      "features": {},
      "reason": "No evidence the scorer could cite.",
      "rubric_version": "differentiation@v1",
      "model": "scorer-ft-v1",
      "abstained": true
    },
    {
      "dimension": "feasibility",
      "score": 4,
      "confidence": 0.75,
      "evidence_ids": [
        "gh-1200#c1"
      ],
      "features": {
        "effort_hours": 190,
        "hours_available": 240,
        "skills_matched": 3,
        "skills_missing": [
          "vector search"
        ]
      },
      "reason": "About 190 hours of work against 240 hours available, with one missing skill.",
      "rubric_version": "feasibility@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "risk",
      "score": 3.5,
      "confidence": 0.6,
      "evidence_ids": [
        "hn-5120#c0"
      ],
      "features": {
        "private_data": false,
        "platform_dependency": "one public API"
      },
      "reason": "No private data is needed, but the product depends on one public API.",
      "rubric_version": "risk@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "learning",
      "score": 4.5,
      "confidence": 0.7,
      "evidence_ids": [
        "gh-1200#c0"
      ],
      "features": {
        "new_skills": [
          "vector search",
          "evaluation"
        ],
        "portfolio_fit": 0.8
      },
      "reason": "The build adds two skills the profile lists as wanted.",
      "rubric_version": "learning@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    }
  ],
  "weakest_dimension": null,
  "what_would_make_go": [
    {
      "change": "Collect evidence the scorers can cite for: competition, differentiation",
      "kind": "evidence",
      "dimension": null,
      "from_score": null,
      "to_score": null,
      "new_score": null,
      "new_verdict": "UNKNOWN",
      "new_stability": "STABLE"
    }
  ],
  "sensitivity": {
    "runs": 0,
    "flipped": 0,
    "flips": []
  },
  "versions": {
    "engine": "m11@v1",
    "rubrics": "r1",
    "profile_weights": "w1"
  },
  "reasons": [
    "Evidence gate failed, so the engine does not guess: 2 independent source(s) found, 3 needed; 1 platform(s) found, 2 needed; no evidence-backed score for: competition, differentiation."
  ],
  "missing": [
    "2 independent source(s) found, 3 needed",
    "1 platform(s) found, 2 needed",
    "no evidence-backed score for: competition, differentiation"
  ]
};

/** All gates passed but confidence is under the minimum. The engine still reports a score field. */
export const lowConfidence: Verdict = {
  "idea_id": "idea-5",
  "version": 1,
  "run_id": "run-validate-5",
  "verdict": "INSUFFICIENT_EVIDENCE",
  "stability": "STABLE",
  "score": 70.5,
  "confidence": 0.39,
  "gates": {
    "evidence": "pass",
    "feasibility": "pass",
    "risk": "pass",
    "duplicate": "pass"
  },
  "gate_details": {},
  "weights": {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20
  },
  "thresholds": {
    "T_go": 70,
    "T_no": 50,
    "floor": 1.5
  },
  "scores": [
    {
      "dimension": "demand_pain",
      "score": 3.5,
      "confidence": 0.3,
      "evidence_ids": [
        "hn-4411#c0",
        "gh-9021#c2",
        "yc-310#c1"
      ],
      "features": {
        "complaint_count": 14,
        "n_sources": 5,
        "n_platforms": 3,
        "recency_months": 4
      },
      "reason": "Fourteen complaints across three platforms describe the same pain in the last four months.",
      "rubric_version": "demand_pain@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "competition",
      "score": 2,
      "confidence": 0.3,
      "evidence_ids": [
        "yc-310#c0",
        "ph-778#c1"
      ],
      "features": {
        "direct_competitors": 6,
        "funded_competitors": 2
      },
      "reason": "Six direct competitors exist and two of them are funded.",
      "rubric_version": "competition@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "differentiation",
      "score": 3,
      "confidence": 0.3,
      "evidence_ids": [
        "ph-778#c3",
        "gh-9021#c0"
      ],
      "features": {
        "gap_overlap": 0.42,
        "nearest_similarity": 0.71
      },
      "reason": "The idea covers a gap that two of the six competitors leave open.",
      "rubric_version": "differentiation@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "feasibility",
      "score": 4,
      "confidence": 0.3,
      "evidence_ids": [
        "gh-1200#c1"
      ],
      "features": {
        "effort_hours": 190,
        "hours_available": 240,
        "skills_matched": 3,
        "skills_missing": [
          "vector search"
        ]
      },
      "reason": "About 190 hours of work against 240 hours available, with one missing skill.",
      "rubric_version": "feasibility@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "risk",
      "score": 3.5,
      "confidence": 0.3,
      "evidence_ids": [
        "hn-5120#c0"
      ],
      "features": {
        "private_data": false,
        "platform_dependency": "one public API"
      },
      "reason": "No private data is needed, but the product depends on one public API.",
      "rubric_version": "risk@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "learning",
      "score": 4.5,
      "confidence": 0.3,
      "evidence_ids": [
        "gh-1200#c0"
      ],
      "features": {
        "new_skills": [
          "vector search",
          "evaluation"
        ],
        "portfolio_fit": 0.8
      },
      "reason": "The build adds two skills the profile lists as wanted.",
      "rubric_version": "learning@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    }
  ],
  "weakest_dimension": "competition",
  "what_would_make_go": [
    {
      "change": "Add 2 more independent source(s)",
      "kind": "evidence",
      "dimension": null,
      "from_score": null,
      "to_score": null,
      "new_score": 70.5,
      "new_verdict": "GO",
      "new_stability": "BORDERLINE"
    }
  ],
  "sensitivity": {
    "runs": 0,
    "flipped": 0,
    "flips": []
  },
  "versions": {
    "engine": "m11@v1",
    "rubrics": "r1",
    "profile_weights": "w1"
  },
  "reasons": [
    "All four gates passed.",
    "Weighted score 70.5 of 100 using the portfolio weights.",
    "Confidence is too low to give a verdict: overall confidence 0.39 is below 0.5."
  ],
  "missing": [
    "overall confidence 0.39 is below 0.5"
  ]
};

/** Feasibility gate failed: the build needs more hours than the profile has. */
export const noGoHours: Verdict = {
  "idea_id": "idea-3",
  "version": 1,
  "run_id": "run-validate-3",
  "verdict": "NO-GO",
  "stability": "STABLE",
  "score": null,
  "confidence": null,
  "gates": {
    "evidence": "pass",
    "feasibility": "fail",
    "risk": "not_checked",
    "duplicate": "not_checked"
  },
  "gate_details": {
    "feasibility": "needs about 420 h, 240 h available, 180 h short"
  },
  "weights": {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20
  },
  "thresholds": {
    "T_go": 70,
    "T_no": 50,
    "floor": 1.5
  },
  "scores": [
    {
      "dimension": "demand_pain",
      "score": 3.5,
      "confidence": 0.8,
      "evidence_ids": [
        "hn-4411#c0",
        "gh-9021#c2",
        "yc-310#c1"
      ],
      "features": {
        "complaint_count": 14,
        "n_sources": 5,
        "n_platforms": 3,
        "recency_months": 4
      },
      "reason": "Fourteen complaints across three platforms describe the same pain in the last four months.",
      "rubric_version": "demand_pain@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "competition",
      "score": 2,
      "confidence": 0.7,
      "evidence_ids": [
        "yc-310#c0",
        "ph-778#c1"
      ],
      "features": {
        "direct_competitors": 6,
        "funded_competitors": 2
      },
      "reason": "Six direct competitors exist and two of them are funded.",
      "rubric_version": "competition@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "differentiation",
      "score": 3,
      "confidence": 0.65,
      "evidence_ids": [
        "ph-778#c3",
        "gh-9021#c0"
      ],
      "features": {
        "gap_overlap": 0.42,
        "nearest_similarity": 0.71
      },
      "reason": "The idea covers a gap that two of the six competitors leave open.",
      "rubric_version": "differentiation@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "feasibility",
      "score": 4,
      "confidence": 0.75,
      "evidence_ids": [
        "gh-1200#c1"
      ],
      "features": {
        "effort_hours": 190,
        "hours_available": 240,
        "skills_matched": 3,
        "skills_missing": [
          "vector search"
        ]
      },
      "reason": "About 190 hours of work against 240 hours available, with one missing skill.",
      "rubric_version": "feasibility@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "risk",
      "score": 3.5,
      "confidence": 0.6,
      "evidence_ids": [
        "hn-5120#c0"
      ],
      "features": {
        "private_data": false,
        "platform_dependency": "one public API"
      },
      "reason": "No private data is needed, but the product depends on one public API.",
      "rubric_version": "risk@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "learning",
      "score": 4.5,
      "confidence": 0.7,
      "evidence_ids": [
        "gh-1200#c0"
      ],
      "features": {
        "new_skills": [
          "vector search",
          "evaluation"
        ],
        "portfolio_fit": 0.8
      },
      "reason": "The build adds two skills the profile lists as wanted.",
      "rubric_version": "learning@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    }
  ],
  "weakest_dimension": null,
  "what_would_make_go": [
    {
      "change": "Cut scope by about 180 h, to what fits in 240 h",
      "kind": "hours",
      "dimension": null,
      "from_score": null,
      "to_score": null,
      "new_score": 70.5,
      "new_verdict": "GO",
      "new_stability": "BORDERLINE"
    },
    {
      "change": "Raise the time budget to about 18 h per person per week",
      "kind": "hours",
      "dimension": null,
      "from_score": null,
      "to_score": null,
      "new_score": 70.5,
      "new_verdict": "GO",
      "new_stability": "BORDERLINE"
    }
  ],
  "sensitivity": {
    "runs": 0,
    "flipped": 0,
    "flips": []
  },
  "versions": {
    "engine": "m11@v1",
    "rubrics": "r1",
    "profile_weights": "w1"
  },
  "reasons": [
    "Feasibility gate failed: needs about 420 h, 240 h available, 180 h short."
  ],
  "missing": []
};

/** Duplicate gate failed: a same-user clone with low differentiation. */
export const noGoDuplicate: Verdict = {
  "idea_id": "idea-4",
  "version": 1,
  "run_id": "run-validate-4",
  "verdict": "NO-GO",
  "stability": "STABLE",
  "score": null,
  "confidence": null,
  "gates": {
    "evidence": "pass",
    "feasibility": "pass",
    "risk": "pass",
    "duplicate": "fail"
  },
  "gate_details": {
    "duplicate": "same core features for the same user as: StudyBuddy (differentiation 2.5 is below 3)"
  },
  "weights": {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20
  },
  "thresholds": {
    "T_go": 70,
    "T_no": 50,
    "floor": 1.5
  },
  "scores": [
    {
      "dimension": "demand_pain",
      "score": 3,
      "confidence": 0.8,
      "evidence_ids": [
        "hn-4411#c0",
        "gh-9021#c2",
        "yc-310#c1"
      ],
      "features": {
        "complaint_count": 14,
        "n_sources": 5,
        "n_platforms": 3,
        "recency_months": 4
      },
      "reason": "Fourteen complaints across three platforms describe the same pain in the last four months.",
      "rubric_version": "demand_pain@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "competition",
      "score": 2,
      "confidence": 0.7,
      "evidence_ids": [
        "yc-310#c0",
        "ph-778#c1"
      ],
      "features": {
        "direct_competitors": 6,
        "funded_competitors": 2
      },
      "reason": "Six direct competitors exist and two of them are funded.",
      "rubric_version": "competition@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "differentiation",
      "score": 2.5,
      "confidence": 0.65,
      "evidence_ids": [
        "ph-778#c3",
        "gh-9021#c0"
      ],
      "features": {
        "gap_overlap": 0.42,
        "nearest_similarity": 0.71
      },
      "reason": "The idea covers a gap that two of the six competitors leave open.",
      "rubric_version": "differentiation@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "feasibility",
      "score": 3,
      "confidence": 0.75,
      "evidence_ids": [
        "gh-1200#c1"
      ],
      "features": {
        "effort_hours": 190,
        "hours_available": 240,
        "skills_matched": 3,
        "skills_missing": [
          "vector search"
        ]
      },
      "reason": "About 190 hours of work against 240 hours available, with one missing skill.",
      "rubric_version": "feasibility@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "risk",
      "score": 3,
      "confidence": 0.6,
      "evidence_ids": [
        "hn-5120#c0"
      ],
      "features": {
        "private_data": false,
        "platform_dependency": "one public API"
      },
      "reason": "No private data is needed, but the product depends on one public API.",
      "rubric_version": "risk@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    },
    {
      "dimension": "learning",
      "score": 3.5,
      "confidence": 0.7,
      "evidence_ids": [
        "gh-1200#c0"
      ],
      "features": {
        "new_skills": [
          "vector search",
          "evaluation"
        ],
        "portfolio_fit": 0.8
      },
      "reason": "The build adds two skills the profile lists as wanted.",
      "rubric_version": "learning@v1",
      "model": "scorer-ft-v1",
      "abstained": false
    }
  ],
  "weakest_dimension": null,
  "what_would_make_go": [
    {
      "change": "Raise differentiation from 2.5 to 3 so it clearly differs from StudyBuddy",
      "kind": "duplicate",
      "dimension": "differentiation",
      "from_score": 2.5,
      "to_score": 3,
      "new_score": 59,
      "new_verdict": "PIVOT",
      "new_stability": "STABLE"
    }
  ],
  "sensitivity": {
    "runs": 0,
    "flipped": 0,
    "flips": []
  },
  "versions": {
    "engine": "m11@v1",
    "rubrics": "r1",
    "profile_weights": "w1"
  },
  "reasons": [
    "Duplicate gate failed: same core features for the same user as: StudyBuddy (differentiation 2.5 is below 3)."
  ],
  "missing": []
};
