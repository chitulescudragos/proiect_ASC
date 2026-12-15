.globl C
.globl main
.section .rodata
L0:
    .asciz "%ld %ld"
L1:
    .asciz "%lu\n"
L2:
    .asciz "Se cere 0 <= k <= n <= 34."
.bss
L3:
    .space 4
L4:
    .space 4
L5:
    .space 4900
.text
C:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %edi
    movl 8(%ebp), %ecx
    movl 12(%ebp), %edx
    movl $1, %eax
    testl %edx, %edx
    je L6
    cmpl %ecx, %edx
    je L6
    imull $35, %ecx, %edi
    addl %edx, %edi
    movl L5(, %edi, 4), %eax
    testl %eax, %eax
    jne L6
    decl %ecx
    subl $8, %esp
    pushl %edx
    pushl %ecx
    call C
    movl %eax, %ebx
    decl 4(%esp)
    call C
    addl $16, %esp
    addl %ebx, %eax
    movl %eax, L5(, %edi, 4)
L6:
    popl %edi
    popl %ebx
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $12, %esp
    pushl $L4
    pushl $L3
    pushl $L0
    call scanf
    addl $24, %esp
    cmpl $2, %eax
    jne L7
    movl L3, %eax
    cmpl $34, %eax
    ja L7
    cmpl %eax, L4
    ja L7
    pushl L4
    pushl L3
    call C
    addl $8, %esp
    pushl %eax
    pushl $L1
    call printf
    xorl %eax, %eax
    leave
    ret
L7:
    subl $4, %esp
    pushl $L2
    call puts
    movl $1, %eax
    leave
    ret
