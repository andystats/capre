export const FALLBACK_COHORT = {
  "meta": {
    "threshold_tau": 0.1725,
    "budget_default": 5.0,
    "n_train": 1500,
    "n_test": 500,
    "superlearner_weights_ancestors": {
      "elastic_glm": 0.3228,
      "additive_gam": 0.3306,
      "hist_gbdt": 0.1756,
      "regularized_rf": 0.1709
    },
    "superlearner_cv_logloss_ancestors": {
      "elastic_glm": 0.17121,
      "additive_gam": 0.17119,
      "hist_gbdt": 0.19783,
      "regularized_rf": 0.1884,
      "superlearner": 0.17334
    }
  },
  "ward_patients": [
    {
      "id": "F1",
      "bed_label": "File 01 \u00b7 Auto Refinance",
      "factual": {
        "auto_paydown_usd": 111.0,
        "savings_transfer_usd": 0.0,
        "extra_work_hours": 4.0,
        "credit_history_years": 14.8,
        "revolving_util_pct": 69.52,
        "cushion_months": 0.03,
        "hard_inquiries_12m": 9.0,
        "overdraft_alerts_12m": 7.0
      },
      "model_risk_before": 0.3536,
      "flat_risk_before": 0.3505,
      "oracle_risk_before": 0.293,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 0.82
          },
          "model_risk_before": 0.3505,
          "model_risk_after": 0.1318,
          "oracle_risk_after": 0.1743,
          "cost": 0.61,
          "icer_per_10pp": 0.28,
          "sigma_md": 0.0271,
          "ess": 181.6,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 4.0,
            "overdraft_alerts_12m": 1.0
          },
          "model_risk_before": 0.3505,
          "model_risk_after": 0.1714,
          "oracle_risk_after": 0.293,
          "cost": 0.28,
          "icer_per_10pp": 0.15,
          "sigma_md": 0.0747,
          "ess": 62.9,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.3536,
          "model_risk_after": 0.3536,
          "oracle_risk_after": 0.293,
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
          "model_risk_before": 0.3536,
          "model_risk_after": 0.1317,
          "oracle_risk_after": 0.1608,
          "cost": 0.97,
          "icer_per_10pp": 0.44,
          "sigma_md": 0.0504,
          "ess": 136.0,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F2",
      "bed_label": "File 02 \u00b7 Debt Consolidation",
      "factual": {
        "auto_paydown_usd": 173.0,
        "savings_transfer_usd": 275.0,
        "extra_work_hours": 3.0,
        "credit_history_years": 8.0,
        "revolving_util_pct": 75.13,
        "cushion_months": 0.98,
        "hard_inquiries_12m": 11.0,
        "overdraft_alerts_12m": 10.0
      },
      "model_risk_before": 0.4024,
      "flat_risk_before": 0.3907,
      "oracle_risk_before": 0.3541,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 2.05
          },
          "model_risk_before": 0.3907,
          "model_risk_after": 0.1621,
          "oracle_risk_after": 0.1812,
          "cost": 0.81,
          "icer_per_10pp": 0.35,
          "sigma_md": 0.0639,
          "ess": 221.1,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 2.0,
            "overdraft_alerts_12m": 1.0
          },
          "model_risk_before": 0.3907,
          "model_risk_after": 0.1358,
          "oracle_risk_after": 0.3541,
          "cost": 0.4,
          "icer_per_10pp": 0.16,
          "sigma_md": 0.0624,
          "ess": 19.6,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.4024,
          "model_risk_after": 0.4024,
          "oracle_risk_after": 0.3541,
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
            "auto_paydown_usd": 250.0,
            "savings_transfer_usd": 300.0
          },
          "model_risk_before": 0.4024,
          "model_risk_after": 0.1078,
          "oracle_risk_after": 0.1535,
          "cost": 1.3,
          "icer_per_10pp": 0.44,
          "sigma_md": 0.0296,
          "ess": 79.7,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F3",
      "bed_label": "File 03 \u00b7 Equipment Line",
      "factual": {
        "auto_paydown_usd": 2.0,
        "savings_transfer_usd": 303.0,
        "extra_work_hours": 1.0,
        "credit_history_years": 7.1,
        "revolving_util_pct": 81.01,
        "cushion_months": 1.49,
        "hard_inquiries_12m": 8.0,
        "overdraft_alerts_12m": 5.0
      },
      "model_risk_before": 0.2573,
      "flat_risk_before": 0.2644,
      "oracle_risk_before": 0.2526,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 2.05
          },
          "model_risk_before": 0.2644,
          "model_risk_after": 0.1558,
          "oracle_risk_after": 0.1729,
          "cost": 0.43,
          "icer_per_10pp": 0.39,
          "sigma_md": 0.034,
          "ess": 132.7,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 3.0,
            "overdraft_alerts_12m": 1.0
          },
          "model_risk_before": 0.2644,
          "model_risk_after": 0.1534,
          "oracle_risk_after": 0.2526,
          "cost": 0.24,
          "icer_per_10pp": 0.21,
          "sigma_md": 0.0616,
          "ess": 60.9,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.2573,
          "model_risk_after": 0.2573,
          "oracle_risk_after": 0.2526,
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
            "auto_paydown_usd": 75.0
          },
          "model_risk_before": 0.2573,
          "model_risk_after": 0.1248,
          "oracle_risk_after": 0.1674,
          "cost": 1.06,
          "icer_per_10pp": 0.8,
          "sigma_md": 0.0186,
          "ess": 144.7,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F4",
      "bed_label": "File 04 \u00b7 Small-Business Loan",
      "factual": {
        "auto_paydown_usd": 100.0,
        "savings_transfer_usd": 118.0,
        "extra_work_hours": 5.0,
        "credit_history_years": 4.1,
        "revolving_util_pct": 82.21,
        "cushion_months": 1.64,
        "hard_inquiries_12m": 7.0,
        "overdraft_alerts_12m": 6.0
      },
      "model_risk_before": 0.3108,
      "flat_risk_before": 0.273,
      "oracle_risk_before": 0.2131,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 2.24
          },
          "model_risk_before": 0.273,
          "model_risk_after": 0.1615,
          "oracle_risk_after": 0.1395,
          "cost": 0.46,
          "icer_per_10pp": 0.41,
          "sigma_md": 0.0424,
          "ess": 68.4,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 1.0,
            "overdraft_alerts_12m": 1.0
          },
          "model_risk_before": 0.273,
          "model_risk_after": 0.1549,
          "oracle_risk_after": 0.2131,
          "cost": 0.27,
          "icer_per_10pp": 0.23,
          "sigma_md": 0.038,
          "ess": 60.2,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.3108,
          "model_risk_after": 0.3108,
          "oracle_risk_after": 0.2131,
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
          "model_risk_before": 0.3108,
          "model_risk_after": 0.1324,
          "oracle_risk_after": 0.1003,
          "cost": 1.08,
          "icer_per_10pp": 0.61,
          "sigma_md": 0.0129,
          "ess": 111.9,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F5",
      "bed_label": "File 05 \u00b7 Home Repair",
      "factual": {
        "auto_paydown_usd": 222.0,
        "savings_transfer_usd": 183.0,
        "extra_work_hours": 2.0,
        "credit_history_years": 7.1,
        "revolving_util_pct": 72.94,
        "cushion_months": 1.13,
        "hard_inquiries_12m": 10.0,
        "overdraft_alerts_12m": 5.0
      },
      "model_risk_before": 0.2905,
      "flat_risk_before": 0.3109,
      "oracle_risk_before": 0.2589,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 1.83
          },
          "model_risk_before": 0.3109,
          "model_risk_after": 0.1645,
          "oracle_risk_after": 0.1617,
          "cost": 0.53,
          "icer_per_10pp": 0.36,
          "sigma_md": 0.0689,
          "ess": 159.7,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 5.0
          },
          "model_risk_before": 0.3109,
          "model_risk_after": 0.1424,
          "oracle_risk_after": 0.2589,
          "cost": 0.12,
          "icer_per_10pp": 0.07,
          "sigma_md": 0.0505,
          "ess": 170.6,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.2905,
          "model_risk_after": 0.2905,
          "oracle_risk_after": 0.2589,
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
            "auto_paydown_usd": 300.0
          },
          "model_risk_before": 0.2905,
          "model_risk_after": 0.1307,
          "oracle_risk_after": 0.1367,
          "cost": 1.11,
          "icer_per_10pp": 0.7,
          "sigma_md": 0.0235,
          "ess": 178.2,
          "used_proxy": false,
          "used_locked": false
        }
      }
    },
    {
      "id": "F6",
      "bed_label": "File 06 \u00b7 Working Capital",
      "factual": {
        "auto_paydown_usd": 80.0,
        "savings_transfer_usd": 141.0,
        "extra_work_hours": 4.0,
        "credit_history_years": 6.0,
        "revolving_util_pct": 75.47,
        "cushion_months": 1.24,
        "hard_inquiries_12m": 8.0,
        "overdraft_alerts_12m": 7.0
      },
      "model_risk_before": 0.238,
      "flat_risk_before": 0.2449,
      "oracle_risk_before": 0.2437,
      "modes": {
        "flat_unpriced": {
          "flipped": true,
          "actions": {
            "cushion_months": 1.6
          },
          "model_risk_before": 0.2449,
          "model_risk_after": 0.1722,
          "oracle_risk_after": 0.1921,
          "cost": 0.27,
          "icer_per_10pp": 0.38,
          "sigma_md": 0.0279,
          "ess": 378.4,
          "used_proxy": false,
          "used_locked": true
        },
        "flat_priced": {
          "flipped": true,
          "actions": {
            "hard_inquiries_12m": 5.0
          },
          "model_risk_before": 0.2449,
          "model_risk_after": 0.1624,
          "oracle_risk_after": 0.2437,
          "cost": 0.09,
          "icer_per_10pp": 0.11,
          "sigma_md": 0.0476,
          "ess": 281.2,
          "used_proxy": true,
          "used_locked": false
        },
        "flat_locked_priced": {
          "flipped": false,
          "actions": {},
          "model_risk_before": 0.238,
          "model_risk_after": 0.238,
          "oracle_risk_after": 0.2437,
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
            "auto_paydown_usd": 125.0
          },
          "model_risk_before": 0.238,
          "model_risk_after": 0.1431,
          "oracle_risk_after": 0.1681,
          "cost": 0.79,
          "icer_per_10pp": 0.83,
          "sigma_md": 0.0224,
          "ess": 362.5,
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
        0.273,
        0.2647,
        0.2522,
        0.209,
        0.1967,
        0.1816,
        0.1718,
        0.1713,
        0.163,
        0.1557,
        0.1429
      ],
      "sigma_md": [
        0.0606,
        0.0437,
        0.0325,
        0.0664,
        0.0594,
        0.0587,
        0.0547,
        0.0388,
        0.0383,
        0.0385,
        0.0448
      ],
      "ess": [
        134.6,
        123.2,
        112.3,
        102.4,
        93.4,
        85.4,
        78.3,
        72.0,
        66.4,
        61.3,
        56.6
      ],
      "per_learner": {
        "elastic_glm": [
          0.3083,
          0.2975,
          0.2863,
          0.2748,
          0.2631,
          0.2511,
          0.239,
          0.2268,
          0.2146,
          0.2024,
          0.1903
        ],
        "additive_gam": [
          0.3425,
          0.3095,
          0.2768,
          0.2454,
          0.2161,
          0.1895,
          0.1659,
          0.1455,
          0.1281,
          0.1136,
          0.1019
        ],
        "hist_gbdt": [
          0.2015,
          0.2253,
          0.2253,
          0.0966,
          0.0966,
          0.0839,
          0.0839,
          0.125,
          0.125,
          0.125,
          0.0957
        ],
        "regularized_rf": [
          0.2134,
          0.2099,
          0.2099,
          0.1953,
          0.1924,
          0.1865,
          0.1872,
          0.1866,
          0.1866,
          0.1866,
          0.1866
        ]
      }
    },
    "capre_manifold_ray": {
      "feature_basis": "6 causal ancestors (propagated via spline SCM)",
      "mean_risk": [
        0.3108,
        0.2357,
        0.131,
        0.0773,
        0.0482,
        0.0307,
        0.0182,
        0.0085,
        0.0074,
        0.0054,
        0.0054
      ],
      "sigma_md": [
        0.0496,
        0.0057,
        0.0283,
        0.0152,
        0.0351,
        0.0288,
        0.0184,
        0.0057,
        0.0085,
        0.0072,
        0.0091
      ],
      "ess": [
        112.5,
        110.1,
        105.0,
        99.8,
        96.2,
        94.1,
        90.5,
        80.7,
        63.0,
        42.6,
        25.5
      ],
      "per_learner": {
        "elastic_glm": [
          0.3477,
          0.2287,
          0.1345,
          0.0738,
          0.0397,
          0.0216,
          0.012,
          0.0068,
          0.0039,
          0.0023,
          0.0014
        ],
        "additive_gam": [
          0.3434,
          0.2417,
          0.1532,
          0.0883,
          0.0476,
          0.0253,
          0.0138,
          0.0078,
          0.0047,
          0.003,
          0.0021
        ],
        "hist_gbdt": [
          0.2408,
          0.2324,
          0.0757,
          0.0502,
          0.0048,
          0.0036,
          0.0027,
          0.0026,
          0.0022,
          0.0013,
          0.0011
        ],
        "regularized_rf": [
          0.2498,
          0.2407,
          0.1385,
          0.0904,
          0.1102,
          0.0861,
          0.0543,
          0.0193,
          0.0245,
          0.02,
          0.0239
        ]
      }
    }
  }
};
