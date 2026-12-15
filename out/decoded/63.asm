.globl main
.section .rodata
L0:
    .asciz "%d %d\n"
L1:
    .asciz "Sunt necesare cel puțin două elemente."
.data
L2:
    .long 8, 3, 5, -4, 9, 1
.text
main:
    movl $6, %ecx
    cmpl $2, %ecx
    jb L7
    movl L2, %eax
    movl L2 + 4, %edx
    cmpl %edx, %eax
    jle L3
    xchgl %eax, %edx
L3:
    movl $2, %ecx
L4:
    cmpl $6, %ecx
    jae L6
    cmpl %edx, L2(, %ecx, 4)
    jge L5
    movl L2(, %ecx, 4), %edx
    cmpl %eax, %edx
    jge L5
    xchgl %eax, %edx
L5:
    incl %ecx
    jmp L4
L6:
    pushl %edx
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
L7:
    subl $8, %esp
    pushl $L1
    call puts
    addl $12, %esp
    movl $1, %eax
    ret
