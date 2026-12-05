export const FALLBACK_COHORT = {
  "meta": {
    "threshold_tau": 0.3562,
    "budget_default": 5.0,
    "n_train": 1000,
    "n_test": 400,
    "superlearner_weights_ancestors": {
      "elastic_glm": 0.2955,
      "additive_gam": 0.2701,
      "hist_gbdt": 0.2124,
      "regularized_rf": 0.222
    },
    "superlearner_cv_logloss_ancestors": {
      "elastic_glm": 0.36264,
      "additive_gam": 0.36795,
      "hist_gbdt": 0.37899,
      "regularized_rf": 0.36876,
      "superlearner": 0.35658
    }
  },
  "ward_patients": [
    {
      "id": "F1",
      "bed_label": "File 01 \u00b7 Auto Refinance",
      "factual": {
        "auto_paydown_usd": 169.0,
        "savings_transfer_usd": 68.0,
        "extra_work_hours": 4.0,
        "credit_history_years": 6.3,
        "revolving_util_pct": 54.89,
        "cushion_months": 1.43,
        "hard_inquiries_12m": 8.0,
        "overdraft_alerts_12m": 2.0
      },
      "model_risk_before": 0.4488,
      "flat_risk_before": 0.4551,
      "oracle_risk_before": 0.3936,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "revolving_util_pct": 48.19
          },
          "model_risk_before": 0.4551,
          "model_risk_after": 0.3517,
          "oracle_risk_after": 0.2833,
          "cost": 0.39,
          "icer_per_10pp": 0.38,
          "sigma_md": 0.0607,
          "ess": 170.8,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 5.0
          },
          "model_risk_before": 0.4551,
          "model_risk_after": 0.3359,
          "oracle_risk_after": 0.3936,
          "cost": 0.09,
          "icer_per_10pp": 0.08,
          "sigma_md": 0.0422,
          "ess": 251.1,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.4488,
          "model_risk_after": 0.4488,
          "oracle_risk_after": 0.3936,
          "cost": 0.0,
          "icer_per_10pp": null,
          "sigma_md": 0.0,
          "ess": null,
          "used_proxy": false,
          "used_locked": false
        },
        "causal_priced": {
          "flipped": true,
          "actions": {
            "auto_paydown_usd": 200.0
          },
          "model_risk_before": 0.4488,
          "model_risk_after": 0.3324,
          "oracle_risk_after": 0.3041,
          "cost": 0.67,
          "icer_per_10pp": 0.57,
          "sigma_md": 0.057,
          "ess": 260.8,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F2",
      "bed_label": "File 02 \u00b7 Debt Consolidation",
      "factual": {
        "auto_paydown_usd": 146.0,
        "savings_transfer_usd": 264.0,
        "extra_work_hours": -0.0,
        "credit_history_years": 6.1,
        "revolving_util_pct": 68.75,
        "cushion_months": 2.48,
        "hard_inquiries_12m": 9.0,
        "overdraft_alerts_12m": 4.0
      },
      "model_risk_before": 0.5449,
      "flat_risk_before": 0.5085,
      "oracle_risk_before": 0.479,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 3.14
          },
          "model_risk_before": 0.5085,
          "model_risk_after": 0.351,
          "oracle_risk_after": 0.345,
          "cost": 0.5,
          "icer_per_10pp": 0.32,
          "sigma_md": 0.0708,
          "ess": 78.1,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 0.0,
            "overdraft_alerts_12m": 1.0
          },
          "model_risk_before": 0.5085,
          "model_risk_after": 0.3533,
          "oracle_risk_after": 0.479,
          "cost": 0.29,
          "icer_per_10pp": 0.19,
          "sigma_md": 0.0067,
          "ess": 105.0,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.5449,
          "model_risk_after": 0.5449,
          "oracle_risk_after": 0.479,
          "cost": 0.0,
          "icer_per_10pp": null,
          "sigma_md": 0.0,
          "ess": null,
          "used_proxy": false,
          "used_locked": false
        },
        "causal_priced": {
          "flipped": true,
          "actions": {
            "auto_paydown_usd": 225.0
          },
          "model_risk_before": 0.5449,
          "model_risk_after": 0.3049,
          "oracle_risk_after": 0.2541,
          "cost": 1.12,
          "icer_per_10pp": 0.47,
          "sigma_md": 0.0341,
          "ess": 89.5,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F3",
      "bed_label": "File 03 \u00b7 Equipment Line",
      "factual": {
        "auto_paydown_usd": 80.0,
        "savings_transfer_usd": 236.0,
        "extra_work_hours": 5.0,
        "credit_history_years": 1.4,
        "revolving_util_pct": 66.02,
        "cushion_months": 2.65,
        "hard_inquiries_12m": 10.0,
        "overdraft_alerts_12m": 9.0
      },
      "model_risk_before": 0.4927,
      "flat_risk_before": 0.6688,
      "oracle_risk_before": 0.4718,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "revolving_util_pct": 48.19
          },
          "model_risk_before": 0.6688,
          "model_risk_after": 0.3453,
          "oracle_risk_after": 0.1924,
          "cost": 1.05,
          "icer_per_10pp": 0.32,
          "sigma_md": 0.2738,
          "ess": 32.8,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "overdraft_alerts_12m": 1.0,
            "hard_inquiries_12m": 0.0
          },
          "model_risk_before": 0.6688,
          "model_risk_after": 0.3499,
          "oracle_risk_after": 0.4718,
          "cost": 0.41,
          "icer_per_10pp": 0.13,
          "sigma_md": 0.0876,
          "ess": 71.4,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.4927,
          "model_risk_after": 0.4927,
          "oracle_risk_after": 0.4718,
          "cost": 0.0,
          "icer_per_10pp": null,
          "sigma_md": 0.0,
          "ess": null,
          "used_proxy": false,
          "used_locked": false
        },
        "causal_priced": {
          "flipped": true,
          "actions": {
            "auto_paydown_usd": 150.0
          },
          "model_risk_before": 0.4927,
          "model_risk_after": 0.2764,
          "oracle_risk_after": 0.2935,
          "cost": 1.03,
          "icer_per_10pp": 0.48,
          "sigma_md": 0.0612,
          "ess": 141.1,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F4",
      "bed_label": "File 04 \u00b7 Small-Business Loan",
      "factual": {
        "auto_paydown_usd": 76.0,
        "savings_transfer_usd": 271.0,
        "extra_work_hours": 1.0,
        "credit_history_years": 4.2,
        "revolving_util_pct": 82.88,
        "cushion_months": 3.14,
        "hard_inquiries_12m": 10.0,
        "overdraft_alerts_12m": 10.0
      },
      "model_risk_before": 0.4839,
      "flat_risk_before": 0.5921,
      "oracle_risk_before": 0.598,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 5.13
          },
          "model_risk_before": 0.5921,
          "model_risk_after": 0.3145,
          "oracle_risk_after": 0.2145,
          "cost": 1.53,
          "icer_per_10pp": 0.55,
          "sigma_md": 0.2157,
          "ess": 2.0,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "overdraft_alerts_12m": 2.0
          },
          "model_risk_before": 0.5921,
          "model_risk_after": 0.3536,
          "oracle_risk_after": 0.598,
          "cost": 0.2,
          "icer_per_10pp": 0.09,
          "sigma_md": 0.1338,
          "ess": 13.5,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.4839,
          "model_risk_after": 0.4839,
          "oracle_risk_after": 0.598,
          "cost": 0.0,
          "icer_per_10pp": null,
          "sigma_md": 0.0,
          "ess": null,
          "used_proxy": false,
          "used_locked": false
        },
        "causal_priced": {
          "flipped": true,
          "actions": {
            "auto_paydown_usd": 175.0
          },
          "model_risk_before": 0.4839,
          "model_risk_after": 0.272,
          "oracle_risk_after": 0.3272,
          "cost": 1.33,
          "icer_per_10pp": 0.63,
          "sigma_md": 0.1163,
          "ess": 17.8,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F5",
      "bed_label": "File 05 \u00b7 Home Repair",
      "factual": {
        "auto_paydown_usd": 146.0,
        "savings_transfer_usd": 0.0,
        "extra_work_hours": 6.0,
        "credit_history_years": 14.2,
        "revolving_util_pct": 59.95,
        "cushion_months": 1.34,
        "hard_inquiries_12m": 8.0,
        "overdraft_alerts_12m": 6.0
      },
      "model_risk_before": 0.4993,
      "flat_risk_before": 0.5922,
      "oracle_risk_before": 0.5908,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "revolving_util_pct": 45.31
          },
          "model_risk_before": 0.5922,
          "model_risk_after": 0.3086,
          "oracle_risk_after": 0.3278,
          "cost": 0.86,
          "icer_per_10pp": 0.3,
          "sigma_md": 0.0549,
          "ess": 103.6,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "overdraft_alerts_12m": 2.0,
            "hard_inquiries_12m": 1.0,
            "savings_transfer_usd": 25.0
          },
          "model_risk_before": 0.5922,
          "model_risk_after": 0.3022,
          "oracle_risk_after": 0.5491,
          "cost": 0.93,
          "icer_per_10pp": 0.32,
          "sigma_md": 0.1714,
          "ess": 74.6,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.4993,
          "model_risk_after": 0.4993,
          "oracle_risk_after": 0.5908,
          "cost": 0.0,
          "icer_per_10pp": null,
          "sigma_md": 0.0,
          "ess": null,
          "used_proxy": false,
          "used_locked": false
        },
        "causal_priced": {
          "flipped": true,
          "actions": {
            "auto_paydown_usd": 200.0
          },
          "model_risk_before": 0.4993,
          "model_risk_after": 0.3095,
          "oracle_risk_after": 0.4212,
          "cost": 0.88,
          "icer_per_10pp": 0.46,
          "sigma_md": 0.0321,
          "ess": 78.1,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F6",
      "bed_label": "File 06 \u00b7 Working Capital",
      "factual": {
        "auto_paydown_usd": 196.0,
        "savings_transfer_usd": 244.0,
        "extra_work_hours": 9.0,
        "credit_history_years": 1.3,
        "revolving_util_pct": 54.71,
        "cushion_months": 2.17,
        "hard_inquiries_12m": 10.0,
        "overdraft_alerts_12m": 8.0
      },
      "model_risk_before": 0.4798,
      "flat_risk_before": 0.5917,
      "oracle_risk_before": 0.6836,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "revolving_util_pct": 42.5
          },
          "model_risk_before": 0.5917,
          "model_risk_after": 0.3391,
          "oracle_risk_after": 0.4666,
          "cost": 0.72,
          "icer_per_10pp": 0.28,
          "sigma_md": 0.1138,
          "ess": 24.1,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "overdraft_alerts_12m": 2.0,
            "hard_inquiries_12m": 1.0
          },
          "model_risk_before": 0.5917,
          "model_risk_after": 0.2819,
          "oracle_risk_after": 0.6836,
          "cost": 0.36,
          "icer_per_10pp": 0.11,
          "sigma_md": 0.1457,
          "ess": 26.5,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.4798,
          "model_risk_after": 0.4798,
          "oracle_risk_after": 0.6836,
          "cost": 0.0,
          "icer_per_10pp": null,
          "sigma_md": 0.0,
          "ess": null,
          "used_proxy": false,
          "used_locked": false
        },
        "causal_priced": {
          "flipped": true,
          "actions": {
            "auto_paydown_usd": 250.0
          },
          "model_risk_before": 0.4798,
          "model_risk_after": 0.2262,
          "oracle_risk_after": 0.5321,
          "cost": 0.88,
          "icer_per_10pp": 0.35,
          "sigma_md": 0.1318,
          "ess": 37.8,
          "used_proxy": false,
          "used_locked": false
        }
      }
    }
  ],
  "model_dependence_rays": {
    "focus_bed": "File 04 \u00b7 Small-Business Loan",
    "steps": [
      0.0,
      0.1,
      0.2,
      0.3,
      0.4,
      0.5,
      0.6,
      0.7,
      0.8,
      0.9,
      1.0
    ],
    "proxy_shortcut_ray": {
      "feature_basis": "All 8 features (including inquiry and alert counts)",
      "mean_risk": [
        0.5921,
        0.5813,
        0.5679,
        0.5431,
        0.5183,
        0.4359,
        0.3796,
        0.3582,
        0.3311,
        0.3122,
        0.2965
      ],
      "sigma_md": [
        0.2107,
        0.2,
        0.1861,
        0.1722,
        0.1558,
        0.1946,
        0.2004,
        0.1823,
        0.172,
        0.1608,
        0.1532
      ],
      "ess": [
        42.6,
        48.1,
        48.7,
        45.7,
        41.6,
        38.0,
        35.3,
        33.3,
        31.9,
        30.8,
        29.9
      ],
      "per_learner": {
        "elastic_glm": [
          0.8874,
          0.8543,
          0.8172,
          0.7771,
          0.7358,
          0.695,
          0.6561,
          0.6206,
          0.5895,
          0.5634,
          0.5429
        ],
        "additive_gam": [
          0.6935,
          0.6888,
          0.6707,
          0.6404,
          0.5994,
          0.5497,
          0.4943,
          0.4373,
          0.3826,
          0.3338,
          0.2934
        ],
        "hist_gbdt": [
          0.32,
          0.32,
          0.32,
          0.32,
          0.32,
          0.1788,
          0.128,
          0.128,
          0.1182,
          0.1182,
          0.1182
        ],
        "regularized_rf": [
          0.5395,
          0.5314,
          0.5294,
          0.4943,
          0.4709,
          0.3888,
          0.3075,
          0.3075,
          0.2893,
          0.2824,
          0.276
        ]
      }
    },
    "capre_manifold_ray": {
      "feature_basis": "6 causal ancestors (propagated via spline SCM)",
      "mean_risk": [
        0.4839,
        0.4595,
        0.3466,
        0.3123,
        0.2638,
        0.227,
        0.1879,
        0.1537,
        0.1275,
        0.1203,
        0.0909
      ],
      "sigma_md": [
        0.1183,
        0.0838,
        0.1556,
        0.1161,
        0.0968,
        0.1103,
        0.0993,
        0.0773,
        0.0645,
        0.0635,
        0.0532
      ],
      "ess": [
        24.6,
        26.2,
        23.7,
        18.3,
        13.5,
        10.6,
        9.8,
        9.4,
        9.2,
        8.8,
        8.0
      ],
      "per_learner": {
        "elastic_glm": [
          0.6346,
          0.5877,
          0.5166,
          0.432,
          0.3501,
          0.2824,
          0.2209,
          0.1738,
          0.1391,
          0.1145,
          0.0982
        ],
        "additive_gam": [
          0.5165,
          0.4336,
          0.3459,
          0.2637,
          0.1976,
          0.1504,
          0.1096,
          0.0798,
          0.0586,
          0.0438,
          0.0336
        ],
        "hist_gbdt": [
          0.3273,
          0.3815,
          0.0818,
          0.13,
          0.13,
          0.089,
          0.0829,
          0.0914,
          0.0899,
          0.1177,
          0.0626
        ],
        "regularized_rf": [
          0.3936,
          0.395,
          0.3746,
          0.3866,
          0.3575,
          0.3784,
          0.3395,
          0.2762,
          0.2317,
          0.2232,
          0.1776
        ]
      }
    }
  }
};
