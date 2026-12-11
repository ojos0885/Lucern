"""English self-checks aligned to the three pages of each English sample workbook."""

ENGLISH_QUESTIONS = {
    "sample_stem_q1": {
        "question": "A condition affects 1 person in 1,000. A screening test returns a positive result for 1% of healthy people. Among 1,000 people tested, about how many healthy people will receive a positive result?",
        "options": {"A": "1", "B": "10", "C": "99", "D": "0"},
        "correct_answer": "B",
        "explanation": "About 999 people are healthy. One percent of 999 is about 10 false positives.",
    },
    "sample_stem_q2": {
        "question": r"In Bayes' formula for $P(D\mid +)$, which group contributes the term $P(+\mid\neg D)P(\neg D)$ to the denominator?",
        "options": {
            "A": "People with the condition who test positive",
            "B": "Healthy people who test positive",
            "C": "People with the condition who test negative",
            "D": "Everyone who tests negative",
        },
        "correct_answer": "B",
        "explanation": "Multiply the fraction of people who are healthy by their chance of testing positive. The product is the fraction of the whole population with a false-positive result.",
    },
    "sample_stem_q3": {
        "question": "Someone sees the test's 99% sensitivity and overlooks how rare the condition is. What is the name of this reasoning error?",
        "options": {},
        "correct_answer": "Base-rate neglect",
        "explanation": "Base-rate neglect means leaving the prior frequency of an event out of an estimate. With a rare condition, even a small false-positive rate can account for most positive results.",
    },
    "sample_hum_q1": {
        "question": "Ice cream sales and beach rescues rise together in the sample city's records. Why might restricting ice cream sales have little effect on rescues?",
        "options": {
            "A": "A correlation below 0.95 is meaningless",
            "B": "Hot weather increases both ice cream purchases and swimming",
            "C": "The sales counts must be incorrect",
            "D": "Ten years of records proves the policy would succeed",
        },
        "correct_answer": "B",
        "explanation": "Weather is a common cause. Closing an ice cream stand leaves the weather and the number of people exposed to swimming risks largely unchanged.",
    },
    "sample_hum_q2": {
        "question": r"What does $P(Y\mid\operatorname{do}(X=x))$ describe in the backdoor adjustment formula?",
        "options": {
            "A": "The distribution of Y after setting X to x through an intervention",
            "B": "The fraction of records where X and Y have the same value",
            "C": "The distribution of Y before observing X",
            "D": "The probability that all possible confounders are absent",
        },
        "correct_answer": "A",
        "explanation": "The do-operator describes setting X deliberately. Simply examining records where X already equals x can retain an association caused by a common factor.",
    },
    "sample_hum_q3": {
        "question": "What do researchers call a factor such as hot weather that influences both the proposed cause and the outcome?",
        "options": {},
        "correct_answer": "Confounder",
        "explanation": "A confounder is a common cause of the exposure and outcome. Comparing groups under comparable weather can help distinguish its contribution.",
    },
    "sample_cert_q1": {
        "question": "The flight will depart anyway. If an empty seat sells for $199 and carrying its passenger costs an additional $50, how does that sale change profit?",
        "options": {
            "A": "Profit increases by $149",
            "B": "Profit decreases by $601",
            "C": "Profit stays the same",
            "D": "The change equals the $800 average cost",
        },
        "correct_answer": "A",
        "explanation": "The sale adds $199 of revenue and $50 of cost, increasing this flight's profit by $149.",
    },
    "sample_cert_q2": {
        "question": r"In the workbook's incremental profit calculation, why is $\Delta FC=0$ when the airline fills a spare seat?",
        "options": {
            "A": "The scheduled flight already incurs the fixed crew and operating costs",
            "B": "Airlines pay no taxes",
            "C": "Passengers require no extra fuel",
            "D": "Fixed costs are always zero",
        },
        "correct_answer": "A",
        "explanation": "The same fixed costs are due whether this seat sells or stays empty. Fuel and service costs added by the passenger still enter the marginal cost.",
    },
    "sample_cert_q3": {
        "question": "What term describes a cost already incurred that the current decision cannot recover?",
        "options": {},
        "correct_answer": "Sunk cost",
        "explanation": "A sunk cost stays the same across the available options. The decision turns on the revenues and costs that change when an option is chosen.",
    },
}
