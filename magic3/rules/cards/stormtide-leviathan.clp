; oracle 7230e24ebec6
; Stormtide Leviathan
; Islandwalk (This creature can't be blocked as long as defending player controls an Island.)
; All lands are Islands in addition to their other types.
; Creatures without flying or islandwalk can't attack.

; Islandwalk is in 3-keywords.clp.
(defrule stormtide-leviathan-islands
   (logical (permanent (id ?p) (prints stormtide-leviathan) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (printed TRUE) (affects types Land)
                   (operations layer 4 add-subtypes Island))))

(defrule stormtide-leviathan-cant-attack
   ?action <- (action (action attack) (object ?creature))
   (exists (permanent (card stormtide-leviathan)))
   (not (permanent (id ?creature) (keywords $? flying|islandwalk $?)))
   =>
   (retract ?action))
