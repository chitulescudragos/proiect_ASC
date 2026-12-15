.globl main
.section .rodata
L0:
    .asciz "%ld %ld"
L1:
    .asciz "%ld"
L2:
    .asciz " %ld"
L3:
    .ascii "\n"
.bss
L4:
    .space 1600
L5:
    .space 4
L6:
    .space 4
L7:
    .space 4
L8:
    .space 4
.text
main:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    pushl $L6
    pushl $L5
    pushl $L0
    call scanf
    addl $12, %esp
    cmpl $2, %eax
    jne L14
    cmpl $20, L5
    ja L14
    movl L6, %esi
    testl %esi, %esi
    js L14
L9:
    testl %esi, %esi
    je L10
    pushl $L8
    pushl $L7
    pushl $L0
    call scanf
    addl $12, %esp
    cmpl $2, %eax
    jne L14
    movl L7, %eax
    movl L8, %edx
    cmpl L5, %eax
    jae L14
    cmpl L5, %edx
    jae L14
    imull L5, %eax
    addl L8, %eax
    movl $1, L4(, %eax, 4)
    imull L5, %edx
    addl L7, %edx
    movl $1, L4(, %edx, 4)
    decl %esi
    jmp L9
L10:
    xorl %esi, %esi
L11:
    cmpl L5, %esi
    je L15
    xorl %edi, %edi
L12:
    movl %esi, %eax
    imull L5, %eax
    addl %edi, %eax
    movl $L1, %edx
    testl %edi, %edi
    je L13
    movl $L2, %edx
L13:
    subl $4, %esp
    pushl L4(, %eax, 4)
    pushl %edx
    call printf
    addl $12, %esp
    incl %edi
    cmpl L5, %edi
    jb L12
    subl $8, %esp
    pushl $0
    call fflush
    addl $12, %esp
    movl $4, %eax
    movl $1, %ebx
    movl $L3, %ecx
    movl $1, %edx
    int $128
    incl %esi
    jmp L11
L14:
    movl $1, %eax
    jmp L16
L15:
    xorl %eax, %eax
L16:
    popl %edi
    popl %esi
    popl %ebx
    leave
    ret
