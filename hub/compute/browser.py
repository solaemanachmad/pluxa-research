"""Manual browser handoff; never silently repeat an uncertain submission."""
from hub.compute.kagglecli import KaggleCLI


def handoff(ref, *, submission_uncertain=True):
    ref = KaggleCLI.validate(ref)
    return {
        "url": "https://www.kaggle.com/code/" + ref,
        "state": "manual_review",
        "submission_uncertain": submission_uncertain,
        "instruction": (
            "Inspect existing notebook versions before taking any action. "
            "Do not submit again until the previous submission is resolved."
            if submission_uncertain else
            "Review notebook configuration and approve execution in the browser."
        ),
    }
