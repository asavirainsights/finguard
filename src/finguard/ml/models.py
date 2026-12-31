"""The compared models behind one interface: fit(X, y, weight) and scores(X)."""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

MODEL_NAMES = ("logistic_regression", "random_forest", "gradient_boosting", "xgboost", "isolation_forest")
LABELS = {"logistic_regression": "Logistic Regression", "random_forest": "Random Forest",
          "gradient_boosting": "Gradient Boosting (sklearn)", "xgboost": "XGBoost", "isolation_forest": "Isolation Forest"}
JOBS = 3


class FraudModel:
    def __init__(self, name: str, seed: int = 42):
        self.name, self.seed = name, seed
        if name == "logistic_regression":
            self.model = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(),
                                       LogisticRegression(max_iter=300, C=0.5))
        elif name == "random_forest":
            self.model = make_pipeline(SimpleImputer(strategy="constant", fill_value=-1),
                                       RandomForestClassifier(n_estimators=120, max_depth=16, min_samples_leaf=4, max_samples=0.35,
                                                              max_features="sqrt", n_jobs=JOBS, random_state=seed))
        elif name == "gradient_boosting":
            self.model = make_pipeline(HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, max_leaf_nodes=31,
                                                                      min_samples_leaf=40, l2_regularization=1.0, random_state=seed))
        elif name == "xgboost":
            self.model = make_pipeline(XGBClassifier(n_estimators=250, learning_rate=0.06, max_depth=6, min_child_weight=5,
                                                     subsample=0.8, colsample_bytree=0.7, reg_lambda=2.0, tree_method="hist",
                                                     max_bin=128, n_jobs=JOBS, random_state=seed))
        elif name == "isolation_forest":
            self.model = make_pipeline(SimpleImputer(strategy="constant", fill_value=-1),
                                       IsolationForest(n_estimators=150, max_samples=4096, n_jobs=1, random_state=seed))
        else:
            raise ValueError(name)

    def fit(self, X: np.ndarray, y: np.ndarray, weight: np.ndarray | None = None) -> FraudModel:
        step = self.model.steps[-1][0]
        if self.name == "isolation_forest":
            self.model.fit(X)                      # unsupervised: labels are deliberately not used
        elif weight is None:
            self.model.fit(X, y)
        else:
            self.model.fit(X, y, **{f"{step}__sample_weight": weight})
        return self

    def scores(self, X: np.ndarray) -> np.ndarray:
        """Ranking score, higher means more suspicious. Not yet a calibrated probability."""
        if self.name == "isolation_forest":
            return -self.model.score_samples(X)
        return self.model.predict_proba(X)[:, 1]
