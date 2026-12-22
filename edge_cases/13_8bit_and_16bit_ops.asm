.data
b_data: .byte -42, 100, 0x5a, 0x13
        .balign 2
w_data: .word -1234, 4321, 0x0f0f, 0x1020

.text
.globl main
main:
    # Intensive 8-bit operations (%al..%bl, %ah..%bh)
    movb b_data, %al
    movb b_data+1, %bl
    movb b_data+2, %cl
    movb b_data+3, %dl
    movb $0x11, %ah
    movb $0x22, %bh
    movb $0x33, %ch
    movb $0x44, %dh

    addb %bl, %al
    addb $7, %ah
    subb %cl, %bl
    xorb %dh, %dl
    andb $0x7f, %al
    orb  $0x80, %bh
    cmpb %ch, %ah
    cmpb $0x20, %cl
    testb $0x0f, %al
    incb %dl
    decb %cl

    movzbl %al, %eax
    movsbl b_data, %ebx
    movzbl %bh, %ecx
    movsbl %dl, %edx

    # Intensive 16-bit 0x66-prefixed operations (%ax..%di)
    movw w_data, %ax
    movw w_data+2, %bx
    movw w_data+4, %cx
    movw w_data+6, %dx
    movw $1000, %si
    movw $-250, %di

    addw %bx, %ax
    addw $15, %cx
    addw $500, %dx
    subw %di, %si
    subw w_data, %ax
    cmpw %dx, %cx
    cmpw $1024, %si

    imulw %cx, %ax
    imulw $7, %bx, %dx
    imulw $300, %si, %di

    movb $2, %cl
    shlw $1, %ax
    shlw $3, %bx
    shlw %cl, %dx

    movzwl %ax, %esi
    movswl w_data, %edi
    movzwl w_data+2, %ecx
    movswl %bx, %edx

    movb $-19, %al
    cbtw
    cwtl

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
