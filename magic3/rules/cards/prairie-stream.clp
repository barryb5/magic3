; oracle 663e313e91a1
; Prairie Stream
; ({T}: Add {W} or {U}.)
; This land enters tapped unless you control two or more basic lands.

; It makes {W} or {U} because it is a Plains Island, which the engine handles.

(defrule prairie-stream-tapped
   (entering (line ?line) (card prairie-stream) (controller ?c))
   (not (and (permanent (id ?a) (controller ?c) (types $? Land $?) (supertypes $? Basic $?))
             (permanent (id ?b&~?a) (controller ?c) (types $? Land $?) (supertypes $? Basic $?))))
   =>
   (propose-tapped ?line))
