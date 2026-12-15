.globl main
.globl atoi
.hidden atoi
.section .rodata
L0:
    .asciz "%d\n"
.bss
L1:
    .space 256
.text
atoi:
    pushl %ebx
    movl 8(%esp), %edx
    xorl %eax, %eax
    xorl %ebx, %ebx
L2:
    movzbl (%edx), %ecx
    cmpb $32, %cl
    je L3
    cmpb $9, %cl
    jb L4
    cmpb $13, %cl
    ja L4
L3:
    incl %edx
    jmp L2
L4:
    cmpb $45, %cl
    sete %bl
    je L5
    cmpb $43, %cl
    jne L6
L5:
    incl %edx
L6:
    movzbl (%edx), %ecx
    subl $48, %ecx
    cmpl $9, %ecx
    ja L7
    imull $10, %eax
    jo L8
    subl %ecx, %eax
    jo L8
    incl %edx
    jmp L6
L7:
    testl %ebx, %ebx
    jne L9
    negl %eax
    jno L9
L8:
    xorl %eax, %eax
L9:
    popl %ebx
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $12, %esp
    pushl stdin
    pushl $256
    pushl $L1
    call fgets
    testl %eax, %eax
    je L10
    call atoi
    addl $8, %esp
    pushl %eax
    pushl $L0
    call printf
    xorl %eax, %eax
    leave
    ret
L10:
    movl $1, %eax
    leave
    ret
