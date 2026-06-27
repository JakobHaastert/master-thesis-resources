#defined in/1.
#defined att_to_remove/2.
#defined mAtt/2.

rArg(X) :- enf(X).
rArg(Y) :- rArg(X), att(Y,X). 

rAtt(X,Y) :- att(X,Y), rArg(X), rArg(Y).
