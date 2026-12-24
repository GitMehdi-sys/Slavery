"""Ordered visual descriptions of the ten classes, with no examples from held-out data."""

import torch

PROMPTS = [
    [
        "someone standing outside a car",
        "a person opening the door of a car to get in",
        "a parked car with no one standing beside it",
    ],
    [
        "a parked car with no one standing beside it",
        "someone stepping out of a car",
        "someone standing outside a car",
    ],
    [
        "a pedestrian carrying luggage",
        "people walking while carrying a bulky object with both hands",
        "a person carrying a large box or heavy bag",
    ],
    [
        "a person outside a building entrance",
        "a pedestrian opening a building door",
        "a person walking through an open doorway",
    ],
    [
        "a bag lying on the ground beside a person",
        "someone bending down to pick something up",
        "a person standing holding an object",
    ],
    [
        "a person standing holding an object",
        "a person bending over to put an object on the ground",
        "a bag lying on the ground beside a person",
    ],
    [
        "a standing person in front of a seat",
        "a person sitting down on a chair",
        "a seated person",
    ],
    [
        "a seated person",
        "a person getting up from a seat",
        "a standing person in front of a seat",
    ],
    [
        "a person with one hand held to their ear",
        "someone talking on a cell phone",
        "a person on a phone call",
    ],
    [
        "a person looking down at a phone",
        "someone texting on their smartphone",
        "a person holding a cellphone with both hands",
    ],
]


@torch.inference_mode()
def captions(net, tokenizer):
    raw = [
        template.format(phrase)
        for template in ["a photo of {}.", "a surveillance image of {}.", "{}"]
        for group in PROMPTS
        for phrase in group
    ]
    batch = tokenizer(
        raw, padding="max_length", max_length=64, truncation=True, return_tensors="pt"
    )
    z = net.get_text_features(input_ids=batch["input_ids"].cuda())
    if not torch.is_tensor(z):
        z = z.pooler_output
    z = torch.nn.functional.normalize(z.float(), dim=-1)
    return z.view(3, 10, 3, -1).mean(0).cpu()
