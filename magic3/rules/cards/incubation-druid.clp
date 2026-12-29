; oracle ab84e8a5693f
; Incubation Druid
; {T}: Add one mana of any type that a land you control could produce. If this creature has a +1/+1 counter on it, add three mana of that type instead.
; {3}{G}{G}: Adapt 3. (If this creature has no +1/+1 counters on it, put three +1/+1 counters on it.)

; The rules that work out what your lands make are in 2-shared.clp.
(deffacts incubation-druid
   (copies-mana (card incubation-druid) (whose yours) (colorless TRUE)))

(defrule incubation-druid-adapt
   (choosing (player ?c))
   (permanent (id ?p) (card incubation-druid) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card incubation-druid)
                   (ability incubation-druid-adapt) (cost 3 G G))))

(defrule incubation-druid-adapt-resolve
   (resolving (ability incubation-druid-adapt) (source ?p))
   (permanent (id ?p) (counters $?counters))
   (test (= (counter-count +1/+1 ?counters) 0))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 3))))
