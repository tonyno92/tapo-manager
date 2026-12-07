from pytapo import Tapo

host = "192.168.10.158"
password = "spaidermanB"

tapo = Tapo(
    host,
    "tonyno92",
    "spaidermanB",
    #cloudPassword=password,
    #transportMethod="kasa"
)
info = tapo.getBasicInfo()
print("Modello:", info["device_info"]["basic_info"]["device_model"])
