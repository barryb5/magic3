; Sagas (rule 715). A card states each of its chapters. The engine adds a lore counter in the main phase, says when a chapter
; is reached, and has a Saga sacrificed after its last one.

; It enters with a lore counter on it. With read ahead, its controller has already chosen how many (rule 715.3b).
(defrule saga-enters
   (entering (line ?line) (card ?card))
   (exists (chapter (card ?card)))
   (not (read-ahead (card ?card)))
   =>
   (assert (proposal (line ?line) (rule enters-with-counters) (counters lore 1))))

(defrule saga-chapter
   (happened (id ?event) (action chapter) (object ?p) (nth ?n))
   (permanent (id ?p) (card ?card) (controller ?c) (left FALSE))
   (chapter (card ?card) (number ?n) (does ?ability))
   =>
   (assert (trigger-pending (ability ?ability) (source ?p) (controller ?c) (event ?event))))
