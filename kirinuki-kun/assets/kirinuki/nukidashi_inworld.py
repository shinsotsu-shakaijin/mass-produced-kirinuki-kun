"""声の抜き出しの部品 Inworld Voice Isolator(コードも学習済みデータも Apache 2.0)。bunri.py から呼ばれる。"""
FOLDER = "koe_inworld"      # 部品の環境を置くフォルダ(_runtime の中)


def load():
    import torch, torchaudio
    from inworld import voice_isolation
    model = voice_isolation.VoiceIsolator(policy="both")   # 話している全員を残す。既定のままだと、一番大きい声だけになる

    def run(a):
        with torch.no_grad():
            y = torch.as_tensor(model.isolate(torch.from_numpy(a.mean(0)), 48000)).float().cpu().reshape(-1)
            return torchaudio.functional.resample(y, 48000, 16000).numpy()
    return 48000, model.device.type, run
