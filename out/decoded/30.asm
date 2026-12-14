.data
v:
    .long -4, 7, 7, 9, -5, 9, 3, 9
n = (. - v) / 4
format:
    .asciz "Maxim = %d, apariții = %u\n"
.text
.globl main
main:
    movl v, %eax
    movl $1, %edx
    movl $1, %ecx
urmatorul:
    cmpl $n, %ecx
    jae rezultat
    cmpl %eax, v(, %ecx, 4)
    jl avanseaza
    je inca_o_aparitie
    movl v(, %ecx, 4), %eax
    movl $1, %edx
    jmp avanseaza
inca_o_aparitie:
    incl %edx
avanseaza:
    incl %ecx
    jmp urmatorul
rezultat:
    pushl %edx
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
