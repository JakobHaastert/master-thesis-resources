{ att_to_remove(X,Y) : rAtt(X,Y) }.
mAtt(X,Y) :- rAtt(X,Y), not att_to_remove(X,Y).

:- not strongly_admissible(X), enf(X).

#minimize { 1,X,Y : att_to_remove(X,Y) }.
#show att_to_remove/2.