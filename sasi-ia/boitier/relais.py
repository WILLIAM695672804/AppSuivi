"""Relais du boîtier vers le serveur central (A-08).

Le relais vide la file d'attente dans l'ordre, par lots, et ne retire un
message qu'après l'accusé de réception du serveur central (QoS 1). Au retour du
réseau, il freine : un rattrapage de trois jours envoyé d'un bloc saturerait la
liaison et le serveur. Il ne lève jamais : coupé, il réessaie plus tard.
"""

import time

LOT = 200
DEBIT_MAX_PAR_S = 200                  # messages par seconde au rattrapage
PAUSE_SANS_RESEAU_S = 5


class Relais:
    """publier(sujet, charge) -> True si l'accusé de réception est obtenu."""

    def __init__(self, file, publier, connecte=lambda: True, dormir=time.sleep,
                 debit_max=DEBIT_MAX_PAR_S):
        self.file = file
        self.publier = publier
        self.connecte = connecte
        self.dormir = dormir
        self.debit_max = debit_max
        self.transmis = 0
        self.echecs = 0

    def vider_un_lot(self):
        """Transmet un lot ; renvoie le nombre de messages transmis."""
        if not self.connecte():
            return 0
        lot = self.file.prochains(LOT)
        envoyes = []
        for identifiant, sujet, charge in lot:
            try:
                accuse = self.publier(sujet, charge)
            except Exception:                    # réseau coupé en cours de lot
                accuse = False
            if not accuse:
                self.echecs += 1
                break                            # l'ordre chronologique prime : on s'arrête
            envoyes.append(identifiant)
        self.file.retirer(envoyes)
        self.transmis += len(envoyes)
        if envoyes and self.debit_max:
            self.dormir(len(envoyes) / self.debit_max)
        return len(envoyes)

    def tourner(self, arreter=lambda: False):
        while not arreter():
            if self.vider_un_lot() == 0:
                self.dormir(PAUSE_SANS_RESEAU_S if not self.connecte() else 1)
