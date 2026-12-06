"""Deterministic connectivity loss/recovery exercise; no external request or USB."""
import json
from .ai import ProviderRouter
from .offline import OfflineController


def main():
    now = [0.0]
    sent = []

    class SimulatedService:
        def reply(self, messages):
            sent.append(messages[-1]["content"])
            if len(sent) == 1:
                raise TimeoutError()
            return "Nouvelle réponse après reconnexion."

    controller = OfflineController(True, clock=lambda: now[0], enabled_channels=("text",))
    router = ProviderRouter(SimulatedService(), controller=controller)
    try:
        samples = []
        for at, text in ((0, "requête interrompue"), (1, "pendant la coupure"), (31, "nouvelle demande")):
            now[0] = at
            router.reply([{"role": "user", "content": text}])
            samples.append({"at_seconds": at, "mode": controller.snapshot()["mode"], "answer_source": router.mode})
        valid = (sent == ["requête interrompue", "nouvelle demande"]
                 and [sample["answer_source"] for sample in samples] == ["offline", "offline", "cloud"])
        print(json.dumps({"simulation": True, "checks_passed": valid,
                          "service_requests": len(sent), "replayed_requests": 0 if valid else None,
                          "samples": samples}, ensure_ascii=False))
        return 0 if valid else 1
    finally:
        router.close()


if __name__ == "__main__":
    raise SystemExit(main())
