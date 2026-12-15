.globl main
.data
L0:
    .long 7, -2, 5, 0, 5, -8, 3
L1:
    .asciz "%d%c"
.text
main:
    pushl %esi
    movl $1, %esi
L2:
    cmpl $7, %esi
    jae L5
    movl L0(, %esi, 4), %eax
    movl %esi, %ecx
L3:
    testl %ecx, %ecx
    je L4
    movl L0 - 4(, %ecx, 4), %edx
    cmpl %eax, %edx
    jle L4
    movl %edx, L0(, %ecx, 4)
    decl %ecx
    jmp L3
L4:
    movl %eax, L0(, %ecx, 4)
    incl %esi
    jmp L2
L5:
    xorl %esi, %esi
    subl $12, %esp
L6:
    cmpl $7, %esi
    jae L8
    movl $32, %edx
    cmpl $6, %esi
    jne L7
    movl $10, %edx
L7:
    pushl %edx
    pushl L0(, %esi, 4)
    pushl $L1
    call printf
    addl $12, %esp
    incl %esi
    jmp L6
L8:
    addl $12, %esp
    popl %esi
    xorl %eax, %eax
    ret
