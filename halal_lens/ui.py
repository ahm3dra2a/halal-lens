VERDICTS = {
    "safe": ("Likely halal", "No flagged ingredients were found and a recognized mark was detected."),
    "unverified": ("Unverified", "The available label evidence is not enough to confirm the product."),
    "doubtful": ("Needs review", "A listed ingredient has a source or interpretation that needs checking."),
    "avoid": ("Avoid", "The label or expiry information contains a serious concern."),
}


def verdict_copy(verdict):
    return VERDICTS[verdict]
