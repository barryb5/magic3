; oracle 18fc3d1848c8
; Exploration Broodship
; Station (Tap another creature you control: Put charge counters equal to its power on this Spacecraft. Station only as a sorcery. It's an artifact creature at 8+.)
; 3+ | You may play an additional land on each of your turns.
; 8+ | Flying
; Once during each of your turns, you may cast a permanent spell from your graveyard by sacrificing a land in addition to paying its other costs.

(deffacts exploration-broodship
   (object-cost (ability another-creature-to-tap) (does tap)))

(defrule exploration-broodship-station
   (choosing (player ?c))
   (permanent (id ?p) (card exploration-broodship) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card exploration-broodship) (speed sorcery)
                   (ability exploration-broodship-station) (pay-with another-creature-to-tap))))

(defrule exploration-broodship-station-cost
   (picking (id ?id) (ability another-creature-to-tap) (controller ?c) (source ?p))
   (permanent (id ?other&~?p) (controller ?c) (types $? Creature $?) (tapped FALSE))
   =>
   (assert (may-pick (for ?id) (object ?other))))

(defrule exploration-broodship-station-resolve
   (resolving (ability exploration-broodship-station) (source ?p) (paid-with ?other))
   (permanent (id ?other) (power ?power))
   (test (> ?power 0))
   =>
   (assert (todo (action add-counters) (object ?p) (counters charge ?power))))

(defrule exploration-broodship-3
   (choosing (player ?c))
   (permanent (id ?p) (card exploration-broodship) (controller ?c) (counters $?counters))
   (test (>= (counter-count charge ?counters) 3))
   =>
   (assert (allowance (player ?c) (what lands) (amount 1) (source ?p))))

(defrule exploration-broodship-8
   (logical (permanent (id ?p) (prints exploration-broodship) (timestamp ?t) (counters $?counters) (left FALSE))
            (test (>= (counter-count charge ?counters) 8)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (printed TRUE) (affects ?p)
                   (operations layer 4 add-types Creature layer 6 add-keywords flying))))

(defrule exploration-broodship-cast
   (choosing (player ?c))
   (turn (active ?c))
   (permanent (id ?p) (card exploration-broodship) (controller ?c) (counters $?counters))
   (test (>= (counter-count charge ?counters) 8))
   (not (note (name exploration-broodship-used) (source ?p)))
   (zone-card (id ?card) (zone graveyard) (owner ?c)
              (types $?types&:(not (or (member$ Instant ?types) (member$ Sorcery ?types) (member$ Land ?types)))))
   =>
   (assert (permit (player ?c) (object ?card) (duration choice) (pay-with any-land) (permit ?p))))

(defrule exploration-broodship-used
   (happened (action cast) (source ?p&~nil))
   (permanent (id ?p) (card exploration-broodship))
   =>
   (assert (note (name exploration-broodship-used) (source ?p) (duration turn))))
