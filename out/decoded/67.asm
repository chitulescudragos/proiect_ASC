.data
v:
    .long 7, -2, 5, 0, 5, -8, 3
n = (. - v) / 4
format:
    .asciz "%d%c"
.text
.globl main
main:
    pushl %esi
    movl $1, %esi
alege:
    cmpl $n, %esi
    jae incepe_afisarea
    movl v(, %esi, 4), %eax
    movl %esi, %ecx
cauta_loc:
    testl %ecx, %ecx
    jz insereaza
    movl v - 4(, %ecx, 4), %edx
    cmpl %eax, %edx
    jle insereaza
    movl %edx, v(, %ecx, 4)
    decl %ecx
    jmp cauta_loc
insereaza:
    movl %eax, v(, %ecx, 4)
    incl %esi
    jmp alege
incepe_afisarea:
    xorl %esi, %esi
    subl $12, %esp
afiseaza:
    cmpl $n, %esi
    jae gata
    movl $32, %edx
    cmpl $(n - 1), %esi
    jne scrie
    movl $10, %edx
scrie:
    pushl %edx
    pushl v(, %esi, 4)
    pushl $format
    call printf
    addl $12, %esp
    incl %esi
    jmp afiseaza
gata:
    addl $12, %esp
    popl %esi
    xorl %eax, %eax
    ret
