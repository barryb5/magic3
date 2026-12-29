; oracle 549742fb7886
; Exotic Orchard
; {T}: Add one mana of any color that a land an opponent controls could produce.

; The rules that work out what other lands make are in 2-shared.clp.
(deffacts exotic-orchard
   (copies-mana (card exotic-orchard) (whose opponents) (colorless FALSE)))
