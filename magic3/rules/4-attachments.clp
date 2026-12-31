; Auras and Equipment. A card file states what each one does, with enchant, equip, attached-gets and attached-cant facts.

; --- What they can be attached to. Asked for the targets of an Aura spell, and with ability attach at any other time. ---

(deffunction any-of (?wanted ?found)
   (if (= (length$ ?wanted) 0) then (return TRUE))
   (progn$ (?one ?wanted) (if (member$ ?one ?found) then (return TRUE)))
   FALSE)

(deffunction right-player (?wanted ?controller ?player)
   (or (eq ?wanted nil) (eq ?wanted (if (eq ?controller ?player) then you else opponent))))

(defrule enchant-permanent
   (picking (id ?id) (ability spell|attach) (card ?card) (source ?aura) (controller ?c))
   (enchant (card ?card) (types $?types) (subtypes $?subtypes) (controller ?whose) (player nil))
   (permanent (id ?p&~?aura) (types $?found) (subtypes $?kinds) (controller ?o) (left FALSE))
   (test (and (any-of ?types ?found) (any-of ?subtypes ?kinds) (right-player ?whose ?c ?o)))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule enchant-player
   (picking (id ?id) (ability spell|attach) (card ?card) (controller ?c))
   (enchant (card ?card) (controller ?whose) (player TRUE))
   (player (id ?p))
   (test (right-player ?whose ?c ?p))
   =>
   (assert (may-pick (for ?id) (player ?p))))

(defrule equipment-goes-on-creatures
   (picking (id ?id) (ability attach) (source ?equipment))
   (permanent (id ?equipment) (subtypes $? Equipment $?))
   (permanent (id ?p&~?equipment) (types $? Creature $?) (left FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; Each hone counter on an Equipment gives the equipped creature +1/+0.
(defrule hone-counters
   (logical (permanent (id ?equipment) (attached-to ?p&~nil) (timestamp ?t) (left FALSE) (subtypes $? Equipment $?)
                       (counters $?counters&:(> (counter-count hone ?counters) 0))))
   =>
   (assert (effect (source ?equipment) (timestamp ?t) (duration source) (affects ?p)
                   (operations layer 7c power (counter-count hone ?counters)))))

; --- Equip: attach this to target creature you control. Only when a sorcery could be cast. ---

(deffacts equip
   (needs-target (ability equip)))

(defrule equip
   (choosing (player ?c))
   (permanent (id ?p) (card ?card) (controller ?c) (subtypes $? Equipment $?))
   (equip (card ?card) (cost $?cost))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card ?card) (ability equip) (cost ?cost) (speed sorcery))))

(defrule equip-targets
   (picking (id ?id) (ability equip) (source ?equipment) (controller ?c))
   (permanent (id ?p&~?equipment) (controller ?c) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule equip-resolve
   (resolving (ability equip) (source ?equipment))
   (target (object ?p))
   =>
   (assert (todo (action attach) (object ?equipment) (host ?p))))

; --- Reconfigure: attach this to another target creature you control, or unattach it. As a sorcery, for the same cost. It
; isn't a creature while it is attached (rule 702.151). ---

(deffacts reconfigure
   (needs-target (ability reconfigure)))

(defrule reconfigure
   (choosing (player ?c))
   (permanent (id ?p) (card ?card) (controller ?c) (attached-to ?host))
   (reconfigure (card ?card) (cost $?cost))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card ?card) (ability reconfigure) (cost ?cost) (speed sorcery)))
   (if (neq ?host nil) then
      (assert (action (action activate) (player ?c) (object ?p) (card ?card) (ability unattach) (cost ?cost) (speed sorcery)))))

(defrule reconfigure-targets
   (picking (id ?id) (ability reconfigure) (source ?equipment) (controller ?c))
   (permanent (id ?p&~?equipment) (controller ?c) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule reconfigure-resolve
   (resolving (ability reconfigure) (source ?equipment))
   (target (object ?p))
   =>
   (assert (todo (action attach) (object ?equipment) (host ?p))))

(defrule unattach-resolve
   (resolving (ability unattach) (source ?equipment))
   =>
   (assert (todo (action unattach) (object ?equipment))))

(defrule reconfigured
   (logical (permanent (id ?p) (prints ?card) (timestamp ?t) (attached-to ~nil) (left FALSE))
            (reconfigure (card ?card)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (printed TRUE) (affects ?p) (operations layer 4 remove-types Creature))))

; --- What they do to the permanent they are on ---

(defrule attached-gets
   (logical (permanent (id ?p) (prints ?card) (timestamp ?t) (attached-to ~nil) (left FALSE))
            (attached-gets (card ?card) (operations $?operations)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (printed TRUE) (affects attached source) (operations ?operations))))

(defrule attached-cant-attack-or-block
   (attached-cant (card ?card) (what ?what&attack|block))
   (permanent (card ?card) (attached-to ?p&~nil))
   ?action <- (action (action ?what) (object ?p))
   =>
   (retract ?action))

(defrule attached-cant-activate
   (attached-cant (card ?card) (what activate))
   (permanent (card ?card) (attached-to ?p&~nil))
   ?action <- (action (action activate|mana) (object ?p))
   =>
   (retract ?action))

(defrule attached-cant-untap
   (attached-cant (card ?card) (what untap))
   (permanent (card ?card) (attached-to ?p&~nil))
   (turn (step untap))
   ?line <- (todo (action untap) (object ?p))
   =>
   (retract ?line))

; --- "Exile target permanent until this leaves the battlefield" (rule 610.3) ---

; Does nothing if this has already left. Phasing out isn't leaving.
(deffunction exile-until-left (?source ?object)
   (if (or (any-factp ((?f permanent)) (and (eq ?f:id ?source) (eq ?f:left FALSE)))
           (any-factp ((?f phased-out)) (eq ?f:id ?source))) then
      (assert (todo (action move) (object ?object) (to exile)))
      (assert (note (name exiled-until-left) (data ?source ?object)))))

; A card gets a new ID when it moves, so remember the one it has in exile.
(defrule exiled-until-left
   ?note <- (note (name exiled-until-left) (data ?source ?object))
   (happened (was ?object) (to exile) (object ?card))
   =>
   (retract ?note)
   (assert (note (name held-until-left) (data ?source ?card))))

; It returns at once, without using the stack, to its owner.
(defrule held-until-left
   ?note <- (note (name held-until-left) (data ?source ?card))
   (not (permanent (id ?source) (left FALSE)))
   (not (phased-out (id ?source)))
   (zone-card (id ?card) (zone exile))
   =>
   (retract ?note)
   (assert (todo (action move) (object ?card) (to battlefield))))
