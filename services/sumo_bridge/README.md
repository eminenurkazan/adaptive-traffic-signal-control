# sumo_bridge

SUMO'yu TraCI ile çalıştırır; her simülasyon adımında yaklaşım bazında trafik ölçümlerini
`traffic.raw` topic'ine yazar, `signal.commands` topic'ini dinleyip gelen planı
`traci.trafficlight.setProgram()` ile uygular ve sonucu `signal.applied`'a yazar.
Mesaj formatları: `docs/contracts.md`.
