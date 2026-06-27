in(X) :- rArg(X), not out(X).
out(X):- rArg(X), not in(X).

fixedPoint(X) :- in(X), defeated(Y):mAtt(Y,X).
defeated(X):- rArg(X), fixedPoint(Y), mAtt(Y,X).

:- in(X), not fixedPoint(X).

strongly_admissible(X) :- in(X).