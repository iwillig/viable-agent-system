%% Project-local derived query rules, adapted from symbolic-tools' rules library.
%% Source: https://github.com/iwillig/symbolic-tools/blob/main/.symbolic/rules.pl
%% Adapted portions copyright (c) 2026 Ivan Willig; MIT License.
%%
%% MIT License
%%
%% Copyright (c) 2026 Ivan Willig
%%
%% Permission is hereby granted, free of charge, to any person obtaining a copy
%% of this software and associated documentation files (the "Software"), to deal
%% in the Software without restriction, including without limitation the rights
%% to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
%% copies of the Software, and to permit persons to whom the Software is
%% furnished to do so, subject to the following conditions:
%%
%% The above copyright notice and this permission notice shall be included in all
%% copies or substantial portions of the Software.
%%
%% THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
%% IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
%% FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
%% AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
%% LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
%% OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
%% SOFTWARE.

%% Calls recorded for this caller spelling and declared arity, retaining each
%% file and line. Bind Function and Arity. Python calls/5 is partial, and these
%% call specifications do not resolve callees.
observed_calls(Function, Arity, CallSites) :-
    findall(site(File, CallSpec, Line),
            calls(Function, Arity, CallSpec, File, Line),
            CallSites).

%% Call sites recorded as local(Name, Arity) calls. Bind Function and Arity.
%% These are observed facts, not a complete or resolved caller list for Python.
observed_local_call_sites(Function, Arity, CallSites) :-
    findall(caller(Caller, CallerArity, File, Line),
            calls(Caller, CallerArity, local(Function, Arity), File, Line),
            CallSites).

%% One row per named Python definition, with the syntax-only call sites inside
%% that exact lexical definition. Callee is source spelling, not a resolved edge.
python_function_call_sites(Id, Name, Qualified, Kind, Arity, File, DefLine, Sites) :-
    py_definition(Id, Name, Qualified, Kind, Arity, File, DefLine, _, _),
    findall(site(CallId, Callee, Form, Positional, Keywords, Unpacks, Line,
                 StartByte, EndByte),
            py_call_site(CallId, Id, Callee, Form, Positional, Keywords,
                         Unpacks, File, Line, StartByte, EndByte),
            Sites).
